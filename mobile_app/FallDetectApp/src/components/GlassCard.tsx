import React from 'react';
import { AppColors } from '../theme/colors';
import { useThemeStyles } from '../theme/useAppTheme';
import { View, StyleSheet, ViewProps } from 'react-native';

interface GlassCardProps extends ViewProps {
  children: React.ReactNode;
}

export default function GlassCard({ children, style, ...props }: GlassCardProps) {
  const styles = useThemeStyles(createStyles);
  return (
    // Lớp ngoài cùng tạo bóng tối (Góc dưới phải)
    <View style={[styles.darkShadow, style]} {...props}>
      {/* Lớp bên trong tạo bóng sáng (Góc trên trái) */}
      <View style={styles.lightShadow}>
        <View style={styles.innerCard}>
          {children}
        </View>
      </View>
    </View>
  );
}

// Màu nền chuẩn của Neumorphism (BẮT BUỘC dùng chung cho cả nền app)


const createStyles = (colors: AppColors) => StyleSheet.create({
  darkShadow: {
    backgroundColor: colors.card,
    borderRadius: 24,
    marginBottom: 20,
    // Bóng tối cho iOS
    shadowColor: colors.shadow,
    shadowOffset: { width: 6, height: 6 },
    shadowOpacity: 0.6,
    shadowRadius: 10,
    // Bóng nổi cơ bản cho Android
    elevation: 8,
  },
  lightShadow: {
    backgroundColor: colors.card,
    borderRadius: 24,
    // Bóng sáng hắt từ góc trên trái (Hoạt động hoàn hảo trên iOS)
    shadowColor: colors.highlight,
    shadowOffset: { width: -6, height: -6 },
    shadowOpacity: 0.9,
    shadowRadius: 10,
  },
  innerCard: {
    backgroundColor: colors.card,
    borderRadius: 24,
    paddingVertical: 18,
    paddingHorizontal: 16,
    overflow: 'hidden',
  },
});

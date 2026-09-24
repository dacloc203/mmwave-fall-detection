import React from 'react';
import { View, StyleSheet, ViewProps } from 'react-native';

interface GlassCardProps extends ViewProps {
  children: React.ReactNode;
}

export default function GlassCard({ children, style, ...props }: GlassCardProps) {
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
const NEO_BG = '#F0F2F5'; 

const styles = StyleSheet.create({
  darkShadow: {
    backgroundColor: NEO_BG,
    borderRadius: 24,
    marginBottom: 20,
    // Bóng tối cho iOS
    shadowColor: '#A6B4C8',
    shadowOffset: { width: 6, height: 6 },
    shadowOpacity: 0.6,
    shadowRadius: 10,
    // Bóng nổi cơ bản cho Android
    elevation: 8,
  },
  lightShadow: {
    backgroundColor: NEO_BG,
    borderRadius: 24,
    // Bóng sáng hắt từ góc trên trái (Hoạt động hoàn hảo trên iOS)
    shadowColor: '#FFFFFF',
    shadowOffset: { width: -6, height: -6 },
    shadowOpacity: 0.9,
    shadowRadius: 10,
  },
  innerCard: {
    backgroundColor: NEO_BG,
    borderRadius: 24,
    paddingVertical: 18,
    paddingHorizontal: 16,
    overflow: 'hidden',
  },
});
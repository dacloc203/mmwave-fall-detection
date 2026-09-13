import React from 'react';
import { View, StyleSheet, ViewProps } from 'react-native';

interface GlassCardProps extends ViewProps {
  children: React.ReactNode;
}

export default function GlassCard({ children, style, ...props }: GlassCardProps) {
  return (
    <View style={[styles.card, style]} {...props}>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: 'rgba(30, 30, 30, 0.6)', // Nền thẻ đậm hơn để nổi bật
    borderColor: 'rgba(255, 255, 255, 0.15)',
    borderWidth: 1,
    borderRadius: 20,       // Bo góc mềm mại hơn
    paddingVertical: 28,    // Tăng khoảng không gian bên trong (trên/dưới)
    paddingHorizontal: 24,  // Tăng khoảng không gian bên trong (trái/phải)
    marginBottom: 20,       // Khoảng cách giữa các thẻ rộng hơn
    overflow: 'hidden',
    justifyContent: 'center',
  },
});
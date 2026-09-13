import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import GlassCard from './GlassCard';
import { colors } from '../theme/colors';

interface StatusPanelProps {
  title: string;
  statusText: string;
  statusColor: string;
}

export default function StatusPanel({ title, statusText, statusColor }: StatusPanelProps) {
  return (
    <GlassCard style={styles.container}>
      <Text style={styles.title}>{title}</Text>
      <View style={styles.statusBadge}>
        <View style={[styles.indicator, { backgroundColor: statusColor }]} />
        <Text style={[styles.statusText, { color: statusColor }]}>{statusText}</Text>
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  container: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  title: {
    color: colors.text,
    fontSize: 18,           // Chữ to hơn
    fontWeight: '700',      // Chữ đậm hơn
  },
  statusBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(0, 0, 0, 0.6)',
    paddingHorizontal: 16,  // Kích thước nút trạng thái to hơn
    paddingVertical: 10,
    borderRadius: 24,
  },
  indicator: {
    width: 10,              // Chấm tròn báo trạng thái to hơn
    height: 10,
    borderRadius: 5,
    marginRight: 10,
  },
  statusText: {
    fontSize: 15,
    fontWeight: 'bold',
  },
});
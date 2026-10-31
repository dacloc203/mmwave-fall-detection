export const lightColors = {
  success: '#3459c7', 
  danger: '#FF3B30',  // Đỏ
  warning: '#FF9500', // Cam vàng (đậm hơn để dễ đọc trên nền sáng)
  text: '#1C1C1E',    // Chữ màu đen xám
  textSecondary: '#8E8E93', // Chữ phụ màu xám nhạt
  glassBorder: 'rgba(255, 255, 255, 0.5)',
  background: '#F0F2F5',
  surface: '#FFFFFF',
  card: '#F0F2F5',
  raised: '#F7F9FC',
  border: '#D9DFE8',
  selected: '#E5EBFD',
  muted: '#667085',
  shadow: '#A6B4C8',
  highlight: '#FFFFFF',
  overlay: 'rgba(15, 23, 42, 0.45)',
  iconBackground: '#1E293B',
  iconText: '#CBD5E1',
  onlineBackground: '#E8F5E9',
  onlineText: '#27632B',
  offlineBackground: '#FDE8E8',
  offlineText: '#B42318',
  warningBackground: '#FFF8D6',
  warningText: '#925B00',
  logOverlay: 'rgba(230, 230, 235, 0.45)',
};

export type AppColors = typeof lightColors;
export const darkColors: AppColors = {
  ...lightColors,
  success: '#91AAFF', danger: '#FF8078', warning: '#FFC46B',
  text: '#F2F4F8', textSecondary: '#B2BDCE', muted: '#AAB6C9',
  background: '#11151D', surface: '#1C2330', card: '#1A2130', raised: '#252E3E',
  border: '#3A465C', selected: '#2C3B60', shadow: '#000000', highlight: '#293348',
  glassBorder: 'rgba(255,255,255,0.1)', overlay: 'rgba(0,0,0,0.65)',
  iconBackground: '#101722', iconText: '#BAC8E0',
  onlineBackground: '#18352A', onlineText: '#9CE1B8',
  offlineBackground: '#3D2529', offlineText: '#FFB4B4',
  warningBackground: '#3A3020', warningText: '#FFD18B', logOverlay: 'rgba(26,33,48,0.9)',
};

// Kept for static style consumers; new UI uses useAppTheme.
export const colors = lightColors;

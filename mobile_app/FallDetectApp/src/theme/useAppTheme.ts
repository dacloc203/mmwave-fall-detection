import { useMemo } from 'react';
import { useSelector } from 'react-redux';
import { DarkTheme, DefaultTheme } from '@react-navigation/native';
import type { RootState } from '../store/store';
import { AppColors, darkColors, lightColors } from './colors';

const themeFor = (dark: boolean, colors: AppColors) => ({
  dark, colors,
  navigation: {
    ...(dark ? DarkTheme : DefaultTheme),
    colors: {
      ...(dark ? DarkTheme.colors : DefaultTheme.colors),
      primary: colors.success, background: colors.background, card: colors.surface,
      text: colors.text, border: colors.border, notification: colors.danger,
    },
  },
});
const themes = { light: themeFor(false, lightColors), dark: themeFor(true, darkColors) };
export function useAppTheme() {
  const mode = useSelector((state: RootState) => state.settings.theme);
  return themes[mode];
}
export function useThemeStyles<T>(factory: (colors: AppColors) => T): T {
  const { colors } = useAppTheme();
  return useMemo(() => factory(colors), [colors, factory]);
}

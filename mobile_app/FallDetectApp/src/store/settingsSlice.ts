import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { AppSettings, defaultSettings } from '../storage/settingsStorage';

const settingsSlice = createSlice({
  name: 'settings',
  initialState: { ...defaultSettings, loaded: false, storageError: false },
  reducers: {
    applySettings: (state, action: PayloadAction<AppSettings>) => {
      Object.assign(state, action.payload, { loaded: true, storageError: false });
    },
    settingsStorageFailed: state => { state.loaded = true; state.storageError = true; },
  },
});
export const { applySettings, settingsStorageFailed } = settingsSlice.actions;
export default settingsSlice.reducer;

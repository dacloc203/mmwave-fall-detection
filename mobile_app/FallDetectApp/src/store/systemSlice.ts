import { createSlice, PayloadAction } from '@reduxjs/toolkit';

interface LogItem {
  id: string;
  time: string;
  message: string;
  type: 'warning' | 'info' | 'danger';
}

const initialState = {
  isSystemOn: false,       // Mặc định tắt
  radarConnected: false,   // Mặc định không có tín hiệu
  hasFallen: false,        // Trạng thái té ngã
  brokerConnected: false,
  deviceOnline: false,
  simConfigured: false,
  simRunning: false,
  simStage: 'unconfigured',
  logs: [] as LogItem[],   // Mảng nhật ký trống
};

const systemSlice = createSlice({
  name: 'system',
  initialState,
  reducers: {
    setSimStatus: (state, action: PayloadAction<{ configured: boolean; running: boolean; stage: string }>) => {
      state.simConfigured = action.payload.configured;
      state.simRunning = action.payload.running;
      state.simStage = action.payload.stage;
    },
    setDeviceOnline: (state, action: PayloadAction<boolean>) => {
      state.deviceOnline = action.payload;
      if (!action.payload) state.radarConnected = false;
    },
    setBrokerConnection: (state, action: PayloadAction<boolean>) => {
      state.brokerConnected = action.payload;
    },
    setSystemPower: (state, action: PayloadAction<boolean>) => {
      state.isSystemOn = action.payload;
      if (!action.payload) state.radarConnected = false; // Tắt nguồn thì ngắt radar
    },
    setRadarConnection: (state, action: PayloadAction<boolean>) => {
      state.radarConnected = action.payload;
    },
    setFallAlert: (state, action: PayloadAction<boolean>) => {
      state.hasFallen = action.payload;
    },
    addLog: (state, action: PayloadAction<LogItem>) => {
      state.logs.unshift(action.payload); // Thêm log mới lên đầu mảng
    },
    clearLogs: (state) => {
      state.logs = [];
    },
    deleteLogs: (state, action: PayloadAction<string[]>) => {
    // Lọc giữ lại những log không nằm trong mảng ID bị xóa
        state.logs = state.logs.filter(log => !action.payload.includes(log.id));
    },
  },
});

export const { setSystemPower, setRadarConnection, setFallAlert, addLog, clearLogs, deleteLogs, setBrokerConnection, setDeviceOnline, setSimStatus } = systemSlice.actions;
export default systemSlice.reducer;

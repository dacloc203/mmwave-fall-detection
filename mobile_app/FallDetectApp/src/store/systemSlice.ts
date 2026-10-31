import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { compareLogs } from '../services/logOrder';

export interface LogItem {
  id: string;
  time: string;
  createdAt?: number;
  sequence?: number;
  source?: 'server' | 'mqtt' | 'fcm';
  message: string;
  type: 'warning' | 'info' | 'danger';
}

const initialState = {
  isSystemOn: null as boolean | null,
  radarConnected: null as boolean | null,
  deviceOnline: null as boolean | null,
  hasFallen: false,
  brokerConnected: false,
  historyLoaded: false,
  historyError: false,
  serverSync: 'unconfigured' as 'unconfigured' | 'syncing' | 'ready' | 'error' | 'auth-required',
  lastServerSync: null as number | null,
  logs: [] as LogItem[],
  hiddenLogIds: [] as string[],
};

const systemSlice = createSlice({
  name: 'system',
  initialState,
  reducers: {
    setBrokerConnection: (state, action: PayloadAction<boolean>) => {
      state.brokerConnected = action.payload;
      if (!action.payload) {
        state.deviceOnline = null;
        state.isSystemOn = null;
        state.radarConnected = null;
      }
    },
    invalidateDeviceState: state => {
      state.deviceOnline = null;
      state.isSystemOn = null;
      state.radarConnected = null;
    },
    setDeviceOnline: (state, action: PayloadAction<boolean>) => {
      state.deviceOnline = action.payload;
      if (!action.payload) {
        state.isSystemOn = null;
        state.radarConnected = null;
      }
    },
    setSystemPower: (state, action: PayloadAction<boolean>) => {
      state.isSystemOn = action.payload;
    },
    setRadarConnection: (state, action: PayloadAction<boolean>) => {
      state.radarConnected = action.payload;
    },
    setFallAlert: (state, action: PayloadAction<boolean>) => {
      state.hasFallen = action.payload;
    },
    addLog: {
      reducer: (state, action: PayloadAction<LogItem>) => {
        if (!state.hiddenLogIds.includes(action.payload.id) && !state.logs.some(log => log.id === action.payload.id)) {
          state.logs.push(action.payload);
          state.logs.sort(compareLogs);
        }
      },
      prepare: (log: LogItem) => ({ payload: { ...log, createdAt: log.createdAt ?? Date.now() } }),
    },
    restoreLogs: (state, action: PayloadAction<LogItem[]>) => {
      const entries = new Map(action.payload.map(log => [log.id, log]));
      state.logs.forEach(log => entries.set(log.id, log));
      state.logs = [...entries.values()].filter(log => !state.hiddenLogIds.includes(log.id)).sort(compareLogs);
      state.historyLoaded = true;
    },
    upsertLogs: (state, action: PayloadAction<LogItem[]>) => {
      // API data can correct an existing event's label/time. Disk hydration
      // uses restoreLogs so it cannot overwrite newer live data.
      const entries = new Map(state.logs.map(log => [log.id, log]));
      action.payload.forEach(log => entries.set(log.id, log));
      state.logs = [...entries.values()].filter(log => !state.hiddenLogIds.includes(log.id)).sort(compareLogs);
    },
    setServerSync: (state, action: PayloadAction<'unconfigured' | 'syncing' | 'ready' | 'error' | 'auth-required'>) => {
      state.serverSync = action.payload;
      if (action.payload === 'ready') state.lastServerSync = Date.now();
    },
    setHistoryError: (state, action: PayloadAction<boolean>) => {
      state.historyError = action.payload;
    },
    clearLogs: state => {
      state.hiddenLogIds = [...new Set([...state.hiddenLogIds, ...state.logs.map(log => log.id)])];
      state.logs = [];
    },
    deleteLogs: (state, action: PayloadAction<string[]>) => {
      state.hiddenLogIds = [...new Set([...state.hiddenLogIds, ...action.payload])];
      state.logs = state.logs.filter(log => !action.payload.includes(log.id));
    },
  },
});

export const {
  setSystemPower, setRadarConnection, setFallAlert, addLog, clearLogs,
  deleteLogs, setBrokerConnection, invalidateDeviceState, restoreLogs, upsertLogs, setHistoryError, setDeviceOnline, setServerSync,
} = systemSlice.actions;
export default systemSlice.reducer;

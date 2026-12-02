import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { compareLogs } from '../services/logOrder';
import type { ServerClockSample } from '../services/clock';
import type { NetworkType } from '../services/network';

export interface LogItem {
  id: string;
  time: string;
  createdAt?: number;
  sequence?: number;
  source?: 'server' | 'mqtt' | 'fcm' | 'app';
  kind?: 'network_request' | 'availability_changed';
  timeBasis?: 'device' | 'server-estimate';
  message: string;
  type: 'warning' | 'info' | 'danger';
}

const initialState = {
  isSystemOn: null as boolean | null,
  radarConnected: null as boolean | null,
  deviceOnline: null as boolean | null,
  networkType: null as NetworkType | null,
  requestedNetwork: null as NetworkType | null,
  hasFallen: false,
  pendingAlertAcknowledgement: false,
  brokerConnected: false,
  historyLoaded: false,
  historyError: false,
  serverSync: 'unconfigured' as 'unconfigured' | 'syncing' | 'ready' | 'error' | 'auth-required',
  lastServerSync: null as number | null,
  lastServerSyncClock: 'device' as 'device' | 'server',
  serverClockSample: null as ServerClockSample | null,
  skippedHistoryRows: 0,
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
        state.networkType = null;
        state.requestedNetwork = null;
      }
    },
    invalidateDeviceState: state => {
      state.deviceOnline = null;
      state.isSystemOn = null;
      state.radarConnected = null;
      state.networkType = null;
      state.requestedNetwork = null;
    },
    setDeviceOnline: (state, action: PayloadAction<boolean>) => {
      state.deviceOnline = action.payload;
      if (!action.payload) {
        state.isSystemOn = null;
        state.radarConnected = null;
        state.networkType = null;
        state.requestedNetwork = null;
      }
    },
    setSystemPower: (state, action: PayloadAction<boolean>) => {
      state.isSystemOn = action.payload;
    },
    setRadarConnection: (state, action: PayloadAction<boolean>) => {
      state.radarConnected = action.payload;
    },
    setNetworkType: (state, action: PayloadAction<NetworkType>) => {
      state.networkType = action.payload;
      if (state.requestedNetwork === action.payload) state.requestedNetwork = null;
    },
    setRequestedNetwork: (state, action: PayloadAction<NetworkType>) => {
      state.requestedNetwork = action.payload;
    },
    setFallAlert: (state, action: PayloadAction<boolean>) => {
      state.hasFallen = action.payload;
    },
    setAlertStatus: (state, action: PayloadAction<{ active: boolean; pendingAcknowledgement: boolean }>) => {
      state.hasFallen = action.payload.active;
      state.pendingAlertAcknowledgement = action.payload.pendingAcknowledgement;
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
    },
    setSkippedHistoryRows: (state, action: PayloadAction<number>) => {
      state.skippedHistoryRows = action.payload;
    },
    completeHistorySync: (state, action: PayloadAction<ServerClockSample | null>) => {
      state.serverSync = 'ready';
      state.serverClockSample = action.payload;
      state.lastServerSync = action.payload?.serverTime ?? Date.now();
      state.lastServerSyncClock = action.payload ? 'server' : 'device';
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
  setSystemPower, setRadarConnection, setFallAlert, setAlertStatus, addLog, clearLogs,
  deleteLogs, setBrokerConnection, invalidateDeviceState, restoreLogs, upsertLogs, setHistoryError, setDeviceOnline, setServerSync,
  setNetworkType, setRequestedNetwork, completeHistorySync, setSkippedHistoryRows,
} = systemSlice.actions;
export default systemSlice.reducer;

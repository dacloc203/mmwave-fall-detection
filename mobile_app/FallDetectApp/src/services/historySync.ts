import { historyApiConfig, HistoryApiConfig } from '../config/historyApi';
import { store, initializeHistory, ingestLogs } from '../store/store';
import { setServerSync, completeHistorySync, setSkippedHistoryRows } from '../store/systemSlice';
import { readHistoryCursor, writeHistoryCursor } from '../storage/logStorage';
import { eventToLog, parseDeviceEvent, parseApiSnapshotRows } from './events';
import { sampleServerClock, monotonicTime } from './clock';

const inFlight = new WeakMap<typeof store, Promise<void>>();
export function syncHistory(config: HistoryApiConfig = historyApiConfig, target = store): Promise<void> {
  const running = inFlight.get(target);
  if (running) return running;
  const operation = synchronize(config, target).finally(() => inFlight.delete(target));
  inFlight.set(target, operation);
  return operation;
}
async function synchronize(config: HistoryApiConfig, target: typeof store) {
  if (!config.baseUrl && !config.deviceId) {
    target.dispatch(setServerSync('unconfigured'));
    return;
  }
  try {
    const base = new URL(config.baseUrl);
    if ((base.protocol !== 'https:' && !(base.protocol === 'http:' && config.allowInsecureHttp)) || base.username || base.password || base.search || base.hash ||
        !/^[a-zA-Z0-9_-]{1,128}$/.test(config.deviceId)) throw new Error('Invalid history API configuration');
    const token = await config.getAccessToken();
    if (!token) {
      target.dispatch(setServerSync('auth-required'));
      return;
    }
    await initializeHistory(target);
    target.dispatch(setServerSync('syncing'));
    const baseUrl = config.baseUrl.replace(/\/+$/, '');
    if (config.format === 'snapshot') {
      const { body, clock } = await requestHistory(`${baseUrl}/api/v1/logs?device_id=${encodeURIComponent(config.deviceId)}&limit=50`, token, base.origin);
      if (body.status !== 'success' || body.device_id !== config.deviceId ||
          !Array.isArray(body.data) || body.data.length > 50) throw new Error('Invalid snapshot response');
      // Envelope/device validation remains strict. Raw snapshot rows are
      // independent: quarantine invalid rows and still ingest valid events.
      const { logs, skippedRows } = parseApiSnapshotRows(body.data, config.deviceId);
      target.dispatch(setSkippedHistoryRows(skippedRows));
      if (body.data.length && !logs.length) throw new Error('No valid history rows');
      await ingestLogs(logs, target);
      target.dispatch(completeHistorySync(clock));
      return;
    }
    const scope = `${baseUrl}|${config.deviceId}`;
    let cursor = await readHistoryCursor(scope);
    // A bound also protects against a broken server returning endless pages.
    for (let page = 0; page < 50; page++) {
      const url = `${baseUrl}/v1/devices/${encodeURIComponent(config.deviceId)}/events?limit=100` +
        (cursor ? `&cursor=${encodeURIComponent(cursor)}` : '');
      const { body, clock } = await requestHistory(url, token, base.origin);
      if (!body || !Array.isArray(body.events) || body.events.length > 100 ||
          typeof body.has_more !== 'boolean' || typeof body.next_cursor !== 'string' ||
          !body.next_cursor || body.next_cursor.length > 2048 ||
          (body.has_more && (!body.events.length || body.next_cursor === cursor)) ||
          (body.events.length && body.next_cursor === cursor)) throw new Error('Invalid history page');
      // Validate the entire page before writing. Historical events are logs only:
      // they must never toggle present power or replay an old fall alarm.
      const logs = body.events.map((event: unknown) => eventToLog(parseDeviceEvent(event, config.deviceId), 'server'));
      await ingestLogs(logs, target);
      // Advance only after all events in this page are durably saved.
      await writeHistoryCursor(scope, body.next_cursor);
      cursor = body.next_cursor;
      if (!body.has_more) {
        target.dispatch(completeHistorySync(clock));
        return;
      }
    }
    throw new Error('History page limit reached; retry to continue');
  } catch (error) {
    if (error instanceof HistoryAuthError) {
      target.dispatch(setServerSync('auth-required'));
      return;
    }
    // Never log tokens/response bodies. MQTT/FCM remain independent of API errors.
    target.dispatch(setServerSync('error'));
  }
}


class HistoryAuthError extends Error {}
async function requestHistory(url: string, token: string, origin: string) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const startedAt = Date.now();
    const startedElapsed = monotonicTime();
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/json', 'Cache-Control': 'no-cache' },
      signal: controller.signal,
    });
    const receivedAt = Date.now();
    const receivedElapsed = monotonicTime();
    const elapsed = receivedElapsed !== null && startedElapsed !== null ? receivedElapsed - startedElapsed : null;
    const clock = sampleServerClock(response.headers?.get?.('Date'), startedAt, receivedAt, elapsed, receivedElapsed ?? undefined);
    if (response.url && new URL(response.url).origin !== origin) throw new Error('Unexpected API origin');
    if (response.status === 401 || response.status === 403) throw new HistoryAuthError();
    if (!response.ok) throw new Error('History API failed');
    return { body: await response.json(), clock };
  } finally {
    clearTimeout(timeout);
  }
}

// Wait briefly for the EC2 bridge to commit the MQTT message before fetching.
// Foreground polling also catches a slower commit without duplicating events.
let refreshTimer: ReturnType<typeof setTimeout> | undefined;
export function scheduleHistorySync() {
  if (!historyApiConfig.baseUrl || !historyApiConfig.deviceId) return;
  if (refreshTimer) clearTimeout(refreshTimer);
  refreshTimer = setTimeout(() => {
    refreshTimer = undefined;
    void syncHistory();
  }, 1200);
}
export function cancelScheduledHistorySync() {
  if (refreshTimer) clearTimeout(refreshTimer);
  refreshTimer = undefined;
}

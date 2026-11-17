/** Pure IoT validation/state helpers, shared with dependency-free protocol tests. */
export type Heartbeat = {
  version: number;
  device_id: string;
  boot_id: string;
  sequence: number;
  system_on: boolean;
  radar_connected: boolean;
  sim?: { stage: string; running?: boolean; pending?: boolean } | null;
};

export class IotTracker {
  private deviceId: string;
  lastSeen: number | null = null;
  private bootId: string | null = null;
  private sequence = -1;
  private legacyActive = false;
  private bridgeRevision = -1;
  private seenEvents = new Set<string>();

  constructor(deviceId = 'pi-01') { this.deviceId = deviceId; }

  heartbeat(payload: string, now: number, retained = false): Heartbeat | null {
    if (retained || payload.length > 16384) return null;
    let data;
    try { data = JSON.parse(payload); } catch { return null; }
    if (!data || data.version !== 1 || data.device_id !== this.deviceId ||
        typeof data.boot_id !== 'string' || !data.boot_id || data.boot_id.length > 128 ||
        !Number.isSafeInteger(data.sequence) || data.sequence < 1 ||
        typeof data.system_on !== 'boolean' || typeof data.radar_connected !== 'boolean') return null;
    if (data.sim != null && (typeof data.sim !== 'object' || typeof data.sim.stage !== 'string' ||
        (data.sim.running !== undefined && typeof data.sim.running !== 'boolean') ||
        (data.sim.pending !== undefined && typeof data.sim.pending !== 'boolean'))) return null;
    if (data.boot_id === this.bootId && data.sequence <= this.sequence) return null;
    this.bootId = data.boot_id;
    this.sequence = data.sequence;
    this.lastSeen = now;
    return data;
  }

  availability(payload: string, now: number): boolean | null {
    if (payload === 'offline') { this.lastSeen = null; return false; }
    if (payload === 'online') {
      // Retained online is a short grace period; a fresh heartbeat must follow.
      if (this.lastSeen === null) this.lastSeen = now;
      return true;
    }
    return null;
  }

  fresh(now: number): boolean {
    return this.lastSeen !== null && now >= this.lastSeen && now - this.lastSeen <= 15000;
  }

  acceptFall(payload: string, active: boolean, retained = false): boolean {
    if (retained || payload.length > 4096) return false;
    if (payload === '1') {
      // A DUP flag alone does not prove the app already handled a message.
      // Legacy messages have no event ID: coalesce only during the active episode.
      if (active || this.legacyActive) return false;
      this.legacyActive = true;
      return true;
    }
    let event;
    try { event = JSON.parse(payload); } catch { return false; }
    if (!event || event.version !== 1 || event.type !== 'fall' || event.device_id !== this.deviceId ||
        typeof event.event_id !== 'string' || !event.event_id || event.event_id.length > 128 ||
        this.seenEvents.has(event.event_id)) return false;
    this.seenEvents.add(event.event_id);
    if (this.seenEvents.size > 128) this.seenEvents.delete(this.seenEvents.values().next().value!);
    return true;
  }

  bridgeState(payload: string): boolean | null {
    let state;
    try { state = JSON.parse(payload); } catch { return null; }
    if (payload.length > 4096 || !state || state.version !== 1 || state.device_id !== this.deviceId ||
        !Number.isSafeInteger(state.revision) || state.revision <= this.bridgeRevision ||
        typeof state.active !== 'boolean' || (state.active && typeof state.alert_id !== 'string')) return null;
    this.bridgeRevision = state.revision;
    if (!state.active) this.dismiss();
    return state.active;
  }

  dismiss(): void { this.legacyActive = false; }
  disconnected(): void { this.lastSeen = null; }
}

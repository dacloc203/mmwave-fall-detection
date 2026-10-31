export interface ServerClockSample {
  serverTime: number;
  deviceTime: number;
  offsetMs: number | null;
  uncertaintyMs: number;
  monotonicAt?: number;
}

// HTTP Date has second precision. Compare clocks without changing event dates
// or the Android system clock. A slow request is not an exact NTP measurement.
export function sampleServerClock(header: string | null | undefined, startedAt: number, receivedAt: number, elapsedMs: number | null, monotonicAt?: number): ServerClockSample | null {
  // Parse the standard HTTP IMF-fixdate directly. Native JS engines need not
  // accept every non-ISO date string supported by the Node test environment.
  const parts = header?.trim().match(/^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), (\d{2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4}) (\d{2}):(\d{2}):(\d{2}) GMT$/);
  const month = parts ? ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'].indexOf(parts[2]) : -1;
  const serverTime = parts ? Date.UTC(+parts[3], month, +parts[1], +parts[4], +parts[5], +parts[6]) : NaN;
  if (!Number.isFinite(serverTime)) return null;
  const reliable = elapsedMs !== null && Number.isFinite(elapsedMs) && elapsedMs >= 0 && elapsedMs <= 10000 &&
    Math.abs(receivedAt - startedAt - elapsedMs) < 2000;
  return {
    serverTime,
    deviceTime: receivedAt,
    offsetMs: reliable ? serverTime - (startedAt + receivedAt) / 2 : null,
    uncertaintyMs: 1000 + Math.max(0, elapsedMs !== null && Number.isFinite(elapsedMs) ? elapsedMs : receivedAt - startedAt) / 2,
    monotonicAt,
  };
}

// RN exposes performance at runtime, but its TS config intentionally excludes
// DOM globals. Keep the narrow runtime check here rather than adding DOM types.
export function monotonicTime(): number | null {
  const clock = (globalThis as { performance?: { now?: () => number } }).performance;
  return typeof clock?.now === 'function' ? clock.now() : null;
}

export function clockWarning(offsetMs: number | null, uncertaintyMs: number | null): string | null {
  if (offsetMs === null || uncertaintyMs === null || Math.abs(offsetMs) <= 5000 + uncertaintyMs) return null;
  const seconds = Math.round(Math.abs(offsetMs) / 1000);
  return `Giờ thiết bị ${offsetMs > 0 ? 'chậm' : 'nhanh'} hơn máy chủ khoảng ${seconds} giây. Hãy bật ngày giờ tự động trong Cài đặt Android.`;
}

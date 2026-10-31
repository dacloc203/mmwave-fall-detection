import type { LogItem } from '../store/systemSlice';

export const formatLogTime = (createdAt: number) =>
  new Date(createdAt).toLocaleString('vi-VN', { hour12: false });

// Sort by event time, never by localized display text or HTTP arrival order.
// The DB sequence resolves timestamps truncated to the same second.
export function compareLogs(a: LogItem, b: LogItem): number {
  return (b.createdAt ?? 0) - (a.createdAt ?? 0) ||
    (b.sequence ?? 0) - (a.sequence ?? 0) || b.id.localeCompare(a.id);
}

export function visibleLogs(logs: LogItem[], serverHistory: boolean): LogItem[] {
  const entries = logs.map(log => {
    // Before network requests had an explicit kind, the Dashboard optimistically
    // logged success. Recover those exact legacy entries as requests, not proof
    // of a hardware switch. Their original timestamps remain untouched.
    if (!log.source && ['Đã chuyển sang mạng WiFi', 'Mất kết nối WiFi, chuyển sang SIM 4G'].includes(log.message)) {
      return {
        ...log, source: 'app' as const, kind: 'network_request' as const, timeBasis: 'device' as const,
        message: `Yêu cầu chuyển mạng: ${log.message === 'Đã chuyển sang mạng WiFi' ? 'Wi-Fi' : 'SIM 4G'} (nhật ký cũ)`,
      };
    }
    return log;
  });
  // Keep old uncorrelated phone logs on disk, but do not mix them into the
  // server timeline. Network command requests are intentionally visible and
  // labeled separately; they cannot be confused with confirmed server events.
  return (serverHistory ? entries.filter(log => log.source === 'server' || log.kind === 'network_request' ||
    (!log.source && /^event:log_\d+$/.test(log.id))) : entries)
    .sort(compareLogs);
}

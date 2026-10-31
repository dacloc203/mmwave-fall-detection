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
  // Keep old uncorrelated phone logs on disk, but do not mix them into the
  // server timeline. Older API builds used event:log_N without a source tag.
  return (serverHistory ? logs.filter(log => log.source === 'server' || (!log.source && /^event:log_\d+$/.test(log.id))) : [...logs])
    .sort(compareLogs);
}

"""Bounded QoS-1 delivery state; timers never block the GPIO or network loops."""
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import math
import time
import uuid

from .. import perf_hook

LOG = logging.getLogger('pi-fall.delivery')


@dataclass
class PendingFall:
    event_id: str
    created: float
    occurred_at: str
    details: dict
    info: object = None
    last_attempt: float = float('-inf')
    fallback_at: float = float('-inf')
    fallback_done: bool = False
    acknowledged: bool = False
    canceled: bool = False


class FallDelivery:
    def __init__(self, *, ack_timeout=10., ttl=180., retry_sec=2., capacity=32, clock=time.monotonic):
        if not all(math.isfinite(v) and v > 0 for v in (ack_timeout, ttl, retry_sec)) or ttl < ack_timeout:
            raise ValueError('Require 0 < MQTT ack timeout <= event TTL and a positive retry interval')
        if not isinstance(capacity, int) or capacity < 1:
            raise ValueError('Delivery capacity must be positive')
        self.ack_timeout, self.ttl, self.retry_sec = ack_timeout, ttl, retry_sec
        self.capacity, self.clock = capacity, clock
        self.events = []
        self.delivered = self.expired = self.overflow = 0
        self.reset_required = False

    def add(self, details=None):
        event = PendingFall(uuid.uuid4().hex, self.clock(), datetime.now(timezone.utc).isoformat(), details or {})
        if len(self.events) >= self.capacity:
            self.overflow += 1
            LOG.error('MQTT fall queue full; local alarm remains active, requesting SIM fallback')
            return event, False
        self.events.append(event)
        return event, True

    def acknowledge(self, mid):
        for event in self.events:
            if event.info is not None and event.info.mid == mid:
                event.acknowledged = True

    def cancel_before(self, when):
        for event in self.events:
            if event.created <= when:
                event.canceled = True

    def reset_transport(self):
        """Called after replacing the old Paho client, never while its loop is running."""
        for event in self.events:
            event.info = None
        self.reset_required = False

    def service(self, now, *, connected, publish, fallback, wifi_lost=False):
        keep = []
        for event in self.events:
            published = event.acknowledged
            if event.info is not None and not published:
                try:
                    published = event.info.is_published()
                except (RuntimeError, ValueError):
                    pass  # Queued QoS1 may retain rc=NO_CONN; on_publish still confirms it.
            if published:
                self.delivered += 1
                self._delivered(event, now)
                continue
            if event.canceled or now - event.created >= self.ttl:
                self.expired += int(not event.canceled)
                self.reset_required |= event.info is not None
                continue
            if connected and event.info is None and now - event.last_attempt >= self.retry_sec:
                event.last_attempt = now
                try:
                    event.info = publish(event)
                except (OSError, RuntimeError, ValueError):
                    LOG.exception('MQTT publish failed; retaining fall event')
            # Re-check synchronous completion before considering SIM fallback.
            if event.info is not None:
                try:
                    if event.info.is_published():
                        self.delivered += 1
                        self._delivered(event, now)
                        continue
                except (RuntimeError, ValueError):
                    pass
            due = wifi_lost or now - event.created >= self.ack_timeout
            if due and not event.fallback_done and now - event.fallback_at >= self.retry_sec:
                event.fallback_at = now
                reason = 'wifi_disconnected' if wifi_lost else 'mqtt_puback_timeout'
                perf_hook.emit('sim_fallback', f"event_id={event.event_id} reason={reason}")
                event.fallback_done = bool(fallback(event, reason))
            keep.append(event)
        self.events = keep

    @staticmethod
    def _delivered(event, now):
        # Broker đã nhận radar/fall_alert (PUBACK QoS1); thời điểm phát hiện trong tick (~20 ms)
        perf_hook.emit('mqtt_puback_fall', f"event_id={event.event_id} "
                                           f"ms_since_queued={(now - event.created) * 1000:.0f}")

    def snapshot(self):
        return dict(pending=len(self.events), broker_acked=self.delivered,
                    expired=self.expired, overflow=self.overflow)

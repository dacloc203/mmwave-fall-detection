"""Shared causal event policy for offline evaluation and the Pi runtime.

This module uses only the standard library. Runtime FallAlarm delegates here.
Times are window END timestamps in seconds, not wall-clock processing times.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class AlarmConfig:
    threshold_on: float = 0.5
    consecutive: int = 2
    threshold_off: float | None = None
    release_sec: float = 0.0
    merge_gap_sec: float = 0.0
    cooldown_sec: float = 0.0

    def __post_init__(self):
        off = self.threshold_on if self.threshold_off is None else self.threshold_off
        if not (math.isfinite(self.threshold_on) and math.isfinite(off)
                and 0 <= off <= self.threshold_on <= 1):
            raise ValueError("Require 0 <= threshold_off <= threshold_on <= 1")
        if isinstance(self.consecutive, bool) or not isinstance(self.consecutive, int) or self.consecutive < 1:
            raise ValueError("consecutive must be a positive integer")
        for name in ("release_sec", "merge_gap_sec", "cooldown_sec"):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")

    @property
    def off(self):
        return self.threshold_on if self.threshold_off is None else self.threshold_off


class EventAlarm:
    """Emit once per episode; never inspect labels or revise an emitted alarm.

    Open after K consecutive p >= threshold_on. Close after p < threshold_off
    continuously for release_sec. A reopening strictly less than merge_gap_sec
    after closure continues the same episode without another alarm. Cooldown
    starts at the emitted alarm; positives during cooldown do not build a run.
    A new alarm needs BOTH a closed episode and an expired cooldown.

    Merge duration is measured from observed closure, so short recordings and
    coarse strides constrain what can be learned about these time parameters.
    """

    def __init__(self, config: AlarmConfig, stride_sec: float):
        if not math.isfinite(stride_sec) or stride_sec <= 0:
            raise ValueError("stride_sec must be finite and positive")
        self.config, self.stride_sec = config, stride_sec
        self.last_alarm = None
        self.reset_sequence()

    def reset_sequence(self):
        """Forget observations across missing data; preserve the alarm cooldown."""
        self.run = 0
        self.active = False
        self.low_since = None
        self.closed_at = None
        self.last_time = None

    def update(self, prob: float, end_sec: float) -> bool:
        if not math.isfinite(prob) or not 0 <= prob <= 1 or not math.isfinite(end_sec):
            raise ValueError("Require a finite probability in [0, 1] and timestamp")
        if self.last_time is not None:
            if end_sec <= self.last_time:
                raise ValueError("Window timestamps must strictly increase")
            if end_sec - self.last_time > 1.5 * self.stride_sec:
                self.reset_sequence()
        self.last_time = end_sec
        cfg = self.config

        if self.active:
            if prob >= cfg.off:
                self.low_since = None
            else:
                if self.low_since is None:
                    self.low_since = end_sec
                if end_sec - self.low_since >= cfg.release_sec:
                    self.active = False
                    self.closed_at = end_sec
                    self.low_since = None
                    self.run = 0
            return False

        if self.closed_at is not None:
            if end_sec - self.closed_at < cfg.merge_gap_sec:
                if prob >= cfg.threshold_on:
                    self.active, self.closed_at = True, None
                return False
            self.closed_at = None

        if self.last_alarm is not None and end_sec - self.last_alarm < cfg.cooldown_sec:
            self.run = 0
            return False
        self.run = self.run + 1 if prob >= cfg.threshold_on else 0
        if self.run >= cfg.consecutive:
            self.active, self.run, self.last_alarm = True, 0, end_sec
            return True
        return False

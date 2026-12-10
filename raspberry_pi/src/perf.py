"""Ghi hiệu năng giữa các core vào bản ghi (chạy ở main process, ghi DẦN từng dòng + flush).

Mỗi cửa sổ mang theo dict `perf` đi qua 3 core, mọi mốc dùng time.monotonic() (CLOCK_MONOTONIC
dùng chung cho mọi process trên cùng máy nên trừ được cho nhau):
  core 0  t_rx      lúc nhận frame cuối của cửa sổ từ radar; ms_col = thời gian tạo cột Doppler;
          dropped   số cột bỏ vì sensor_q đầy (cộng dồn); missed = số frame radar mất (cộng dồn)
  core 1  t_get     lúc lấy cột đó khỏi sensor_q; q_depth = số cột còn chờ trong sensor_q;
          t_out     lúc có P(fall)
  core 2  t_in      lúc nhận kết quả; t_dec = lúc luật báo động quyết định xong
  main    t_main    lúc main nhận báo cáo
<tên>_perf.csv   1 dòng/cửa sổ: độ trễ từng chặng + tải CPU từng core, nhiệt độ, xung nhịp.
<tên>_events.csv mốc sự kiện core 2: phát hiện ngã, còi bật, gửi mạng, tắt còi/ACK, mất cột, watchdog;
                 và mốc mạng (alert/perf_hook.py): publish radar/fall_alert, PUBACK broker, bridge_state
                 (server tạo cảnh báo), app dismiss, ACK phần cứng, SIM fallback/SMS/gọi. Cột time (giờ địa
                 phương +múi giờ) và epoch_ms lấy bằng time.time() NGAY tại nơi xảy ra để so với log app.
Tóm tắt (trung bình / p95 / lớn nhất) đưa vào <tên>.json khi thoát.
"""
import csv
from datetime import datetime
from pathlib import Path
import time

import numpy as np

PERF_COLUMNS = ["window", "end_sec", "time", "core0_ms_col", "q01_ms", "q_depth", "core1_ms_img", "core1_ms_model",
                "q12_ms", "core2_ms_rule", "q2m_ms", "e2e_ms", "dropped", "missed",
                "cpu0_pct", "cpu1_pct", "cpu2_pct", "cpu3_pct", "temp_c", "freq_mhz"]
EVENT_COLUMNS = ["time", "epoch_ms", "mono", "event", "detail"]
SUMMARY_KEYS = ["core0_ms_col", "q01_ms", "core1_ms_img", "core1_ms_model", "q12_ms", "core2_ms_rule", "q2m_ms",
                "e2e_ms", "q_depth", "temp_c"]


def wall_from_mono(mono, now_mono=None, now_wall=None):
    """Đổi mốc monotonic sang giờ thực (theo độ lệch hiện tại giữa hai đồng hồ)."""
    now_mono = time.monotonic() if now_mono is None else now_mono
    now_wall = time.time() if now_wall is None else now_wall
    return iso_local(now_wall - (now_mono - mono))


def iso_local(wall):
    """Giờ địa phương có múi giờ, đến mili giây, vd. 2026-12-10T13:32:41.011+07:00."""
    return datetime.fromtimestamp(wall).astimezone().isoformat(timespec="milliseconds")


def clock_status():
    """Đồng hồ Pi có đồng bộ NTP không (cần để so mốc thời gian với log app/server)."""
    import subprocess
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "-p", "Timezone"],
                             capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    return dict(ntp_synchronized=values.get("NTPSynchronized") == "yes", timezone=values.get("Timezone"))


class SystemSampler:
    """Tải CPU từng core (từ /proc/stat, tính giữa hai lần đọc), nhiệt độ SoC, xung nhịp core 0.
    Không có file (máy không phải Linux/Pi) -> trả None, không báo lỗi."""

    def __init__(self, stat="/proc/stat", temp="/sys/class/thermal/thermal_zone0/temp",
                 freq="/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"):
        self.stat, self.temp, self.freq = Path(stat), Path(temp), Path(freq)
        self._last = self._read_stat()

    def _read_stat(self):
        try:
            lines = self.stat.read_text().splitlines()
        except OSError:
            return None
        cores = {}
        for line in lines:
            parts = line.split()
            if parts and parts[0].startswith("cpu") and parts[0] != "cpu":
                values = [int(v) for v in parts[1:]]
                idle = values[3] + (values[4] if len(values) > 4 else 0)   # idle + iowait
                cores[int(parts[0][3:])] = (sum(values), idle)
        return cores

    @staticmethod
    def _read_number(path, scale):
        try:
            return int(path.read_text().strip()) / scale
        except (OSError, ValueError):
            return None

    def sample(self):
        now, last = self._read_stat(), self._last
        self._last = now
        loads = {}
        if now and last:
            for core, (total, idle) in now.items():
                if core in last:
                    d_total, d_idle = total - last[core][0], idle - last[core][1]
                    loads[core] = round(100.0 * (d_total - d_idle) / d_total, 1) if d_total > 0 else None
        return dict(cpu=loads, temp_c=self._read_number(self.temp, 1000.0),
                    freq_mhz=self._read_number(self.freq, 1000.0))


def _ms(later, earlier):
    if later is None or earlier is None:
        return None
    return round((later - earlier) * 1000.0, 2)


def _fmt(value):
    return "" if value is None else value


class PerfRecorder:
    """Mở <tên>_perf.csv và <tên>_events.csv ngay khi bắt đầu, ghi + flush từng dòng (mất điện vẫn còn dữ liệu
    tới dòng cuối)."""

    def __init__(self, folder, name, sampler=None):
        folder = Path(folder)
        self.perf_path, self.events_path = folder / f"{name}_perf.csv", folder / f"{name}_events.csv"
        self._perf_file = open(self.perf_path, "w", newline="", encoding="utf-8")
        self._events_file = open(self.events_path, "w", newline="", encoding="utf-8")
        self._perf, self._events = csv.writer(self._perf_file), csv.writer(self._events_file)
        self._perf.writerow(PERF_COLUMNS)
        self._events.writerow(EVENT_COLUMNS)
        self._perf_file.flush()
        self._events_file.flush()
        self.sampler = SystemSampler() if sampler is None else sampler
        self.values = {key: [] for key in SUMMARY_KEYS}
        self.n_windows, self.n_events, self.gaps, self.faults = 0, 0, 0, 0
        self.last_dropped, self.last_missed = 0, 0
        self.closed = False
        self.clock = clock_status()

    def window(self, row, perf, t_main=None):
        """row = (window, end_sec, prob, fired, ms_img, ms_model); perf = dict mốc thời gian (có thể thiếu khóa)."""
        if self.closed:
            return
        t_main = time.monotonic() if t_main is None else t_main
        perf = perf or {}
        self.n_windows += 1
        system = self.sampler.sample()
        values = dict(
            core0_ms_col=perf.get("ms_col"),
            q01_ms=_ms(perf.get("t_get"), perf.get("t_rx")),
            q_depth=perf.get("q_depth"),
            core1_ms_img=round(row[4], 2),
            core1_ms_model=round(row[5], 2),
            q12_ms=_ms(perf.get("t_in"), perf.get("t_out")),
            core2_ms_rule=_ms(perf.get("t_dec"), perf.get("t_in")),
            q2m_ms=_ms(t_main, perf.get("t_dec")),
            e2e_ms=_ms(perf.get("t_dec"), perf.get("t_rx")),
            temp_c=system["temp_c"],
        )
        for key in SUMMARY_KEYS:
            if values[key] is not None:
                self.values[key].append(values[key])
        self.last_dropped = perf.get("dropped", self.last_dropped)
        self.last_missed = perf.get("missed", self.last_missed)
        cpu = system["cpu"]
        self._perf.writerow([row[0], round(row[1], 2), wall_from_mono(t_main)] +
                            [_fmt(values[k]) for k in ("core0_ms_col", "q01_ms", "q_depth", "core1_ms_img",
                                                       "core1_ms_model", "q12_ms", "core2_ms_rule", "q2m_ms", "e2e_ms")] +
                            [_fmt(perf.get("dropped")), _fmt(perf.get("missed"))] +
                            [_fmt(cpu.get(i)) for i in range(4)] +
                            [_fmt(system["temp_c"]), _fmt(system["freq_mhz"])])
        self._perf_file.flush()

    def event(self, name, mono=None, detail="", wall=None):
        """wall = time.time() lấy NGAY tại nơi xảy ra (core 2 / thread MQTT) -> cột time và epoch_ms để so với log app."""
        if self.closed:
            return
        mono = time.monotonic() if mono is None else mono
        if wall is None:
            wall = time.time() - (time.monotonic() - mono)
        if name == "gap":
            self.gaps += 1
        elif name == "watchdog":
            self.faults += 1
        self.n_events += 1
        self._events.writerow([iso_local(wall),
                               int(wall * 1000), round(mono, 3), name, detail])   # cắt như isoformat
        self._events_file.flush()

    def summary(self):
        stats = {}
        for key, values in self.values.items():
            if values:
                arr = np.asarray(values, dtype=float)
                stats[key] = dict(mean=round(float(arr.mean()), 2), p95=round(float(np.percentile(arr, 95)), 2),
                                  max=round(float(arr.max()), 2))
        return dict(windows=self.n_windows, clock=self.clock, stats=stats, dropped_columns=self.last_dropped, missed_frames=self.last_missed,
                    gaps=self.gaps, watchdog_faults=self.faults, events=self.n_events,
                    files=[self.perf_path.name, self.events_path.name])

    def close(self):
        """Đóng file; không có cửa sổ và sự kiện nào thì xóa 2 file (chỉ có dòng tiêu đề)."""
        if self.closed:
            return
        self.closed = True
        self._perf_file.close()
        self._events_file.close()
        if not self.n_windows and not self.n_events:
            for path in (self.perf_path, self.events_path):
                path.unlink(missing_ok=True)

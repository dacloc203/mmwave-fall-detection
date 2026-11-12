#!/usr/bin/env python3
"""Pi 4: relay, nut nhan-nha, MQTT tuong thich app ESP32.
GPIO danh so BCM. Wi-Fi do Raspberry Pi OS quan ly.
Chay: python pi_fall_controller.py --keyboard
Phim f + Enter: te nga; s + Enter: tat coi + ACK bridge; q + Enter: thoat.
"""
import argparse
import json
import os
import re
import subprocess
from datetime import datetime
import math
from pathlib import Path
import logging
import queue
import select
import signal
import sys
import threading
import time
import uuid
from contextlib import ExitStack

import paho.mqtt.client as mqtt
from gpiozero import Button, OutputDevice, LED

BROKER = "15.134.228.181"
PORT = 1883
RELAY_PIN = 23
FALL_SIM_PIN = 27
BUTTON_PIN = 16
RELAY_ACTIVE_LOW = False
# LED roi tuy chon; khong dung GPIO23 vi relay da chiem chan nay.
RED_LED_PIN = 24    # chan vat ly 18
GREEN_LED_PIN = 25  # chan vat ly 22
DEBOUNCE_SECONDS = 0.050
LOG = logging.getLogger("pi-fall")

# ================= ACK CHO BRIDGE FCM MOI ================================
# Phai trung --device-id pi-01 tren server. Khong doi cac topic cu.
# Bridge gui JSON retained tren system/alert_state. Pi KHONG tu tao alert_id.
# Nut BCM16 (chan vat ly 36) noi xuong GND: nhan-roi-nha -> tat coi + ACK.
# Phim s + Enter thu cung logic. Lenh dismiss tu app chi tat coi, khong lap ACK.
# ACK QoS1, retain=False; chi dung dung alert_id/revision nhan tu bridge.
# Chi xac nhan hoan tat khi bridge tra state inactive/revision moi.
# ACK cho gui lai nam trong RAM: thoat/reboot Pi se mat yeu cau chua gui.
# Neu nhan nut qua som, cho state toi da 10s; qua han can nhan lai.
# SIM goi/SMS da xep hang van theo logic cu; ACK nay chi dung FCM va tat coi.
DEVICE_ID = os.environ.get("DEVICE_ID", "pi-01")
ALERT_STATE_TOPIC = "system/alert_state"
HARDWARE_ACK_TOPIC = "device/alert_ack"
ACK_RETRY_SECONDS = 2.0
ACK_STATE_WAIT_SECONDS = 10.0


# ================= HUONG DAN CHUYEN MO PHONG -> RADAR THAT =================
# Hien tai: GIU dong SIMULATION_MODE = True de chay code mo phong cu.
# python src/code_IOT.py --keyboard  (f + Enter: nga; s: tat coi; q: thoat)
# Khi da hoan thien RadarAdapter ben duoi:
#   1) COMMENT dong True, BO COMMENT dong False.
#   2) Dien SERIAL_PORT, SERIAL_BAUD, MODEL_PATH; sua giao thuc UART neu can.
#   3) Hoan thien 4 ham cua RadarAdapter, sau do dat ADAPTER_READY = True.
#   4) Chay python src/code_IOT.py (khong can --keyboard).
# Khong xoa code mo phong. Che do that tu vo hieu hoa nut gia nga va phim f.
# Nut tat coi vat ly va lenh dismiss tu app van hoat dong trong ca hai che do.
SIMULATION_MODE = True
# SIMULATION_MODE = False

SERIAL_PORT = "/dev/ttyUSB0"  # Kiem tra: python -m serial.tools.list_ports -v
# Uu tien /dev/serial/by-id/... neu co; khong doan thu tu ttyUSB0/ttyACM0.
SERIAL_BAUD = None  # BAT BUOC dien dung baud cua firmware radar, khong tu doan.
MODEL_PATH = ""    # Duong dan tuyet doi, hoac tuong doi voi thu muc raspberry_pi.
ADAPTER_READY = False
# Chi dat True SAU KHI thay cac NotImplementedError trong RadarAdapter.

# CAC GIA TRI DUOI DAY CHI LA VI DU KHOI DAU, CAN HIEU CHINH TREN TAP VALIDATION.
FALL_THRESHOLD = 0.80
CLEAR_THRESHOLD = 0.30
CONFIRM_WINDOWS = 3
CLEAR_WINDOWS = 3
# So cua so LIEN TIEP, khong phai so frame radar. Phu thuoc stride cua model.
RESULT_MAX_AGE = 3.0  # Giay toi da giua cac ket qua; tang neu inference cham hon.
STREAM_TIMEOUT = 5.0 # Khong co byte UART trong khoang nay -> ket noi lai.


# ====================== SIM QUA UART GPIO14/15 ===========================
# GPIO14/TXD (chan 8) -> RX modem; GPIO15/RXD (chan 10) <- TX modem.
# Bat UART, tat serial login console. Dung /dev/serial0, khong doan ttyAMA0.
# UART Pi la logic 3.3V; module tran co the 1.8V: CAN DOI MUC PHU HOP.
# Hien tai CHI dung SIM goi/SMS: modem phai duoc cap nguon/khoi dong san
# bang mach cua ban. Code KHONG khoi tao hay dieu khien PWR_EN_SIM.
# PWR_EN_SIM chi danh cho che do INTERNET QUA SIM (dang comment ben duoi).
# Day la tin hieu enable HIGH cho MACH NGOAI, KHONG cap nguon modem tu GPIO
# va KHONG tuong duong chan PWRKEY (thuong can xung rieng).
# Du phong BCM26 (chan vat ly 37) cho che do Internet; hien khong su dung.
PWR_EN_SIM = 26
SIM_PORT = "/dev/serial0"
SIM_BAUD = int(os.environ.get("SIM_BAUD", "115200"))  # Vi du; xac nhan theo modem.
SIM_PHONE = os.environ.get("SIM_PHONE", "")  # Vi du +84...; KHONG commit so that.
SIM_ALERT_ENABLED = True
# f trong che do mo phong VAN tao goi/SMS THAT neu Wi-Fi mat va so da cau hinh.
# Dat SIM_ALERT_ENABLED=False khi chi muon thu relay/MQTT, khong goi/SMS.
SIM_CALL_SECONDS = 25  # Thoi gian toi da tinh tu khi ATD duoc chap nhan.
SIM_COOLDOWN_SECONDS = 120  # Gom cac su kien gan nhau de tranh goi lien tuc.
SIM_EVENT_TTL = 180  # Bo yeu cau chua xu ly qua cu; queue chi nam trong RAM.
SIM_SETUP_TIMEOUT = 75  # Cho modem boot, SIM READY, dang ky mang.
WIFI_INTERFACE = "wlan0"
WIFI_POLL_SECONDS = 1.0
WIFI_STALE_SECONDS = 4.0


class WifiMonitor(threading.Thread):
    """Theo doi ket noi Wi-Fi qua NetworkManager, KHONG dong nhat voi MQTT.
    Wi-Fi con noi router nhung router mat Internet KHONG kich fallback nay.
    Unknown (nmcli loi/tre) khong tu coi la mat Wi-Fi; log de nguoi dung biet.
    """
    def __init__(self):
        super().__init__(name="wifi-monitor", daemon=True)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.value = None
        self.checked_at = 0.0

    def snapshot(self):
        with self.lock:
            if time.monotonic() - self.checked_at > WIFI_STALE_SECONDS:
                return None
            return self.value

    def run(self):
        previous = "initial"
        while not self.stopping.is_set():
            value = None
            try:
                result = subprocess.run(
                    ["nmcli", "-g", "GENERAL.STATE", "device", "show", WIFI_INTERFACE],
                    capture_output=True, text=True, timeout=2, check=True,
                    env={**os.environ, "LC_ALL": "C"},
                )
                match = re.match(r"\s*(\d+)", result.stdout)
                if match is None:
                    raise ValueError("Khong doc duoc GENERAL.STATE")
                # NM_DEVICE_STATE: 100=activated, 0=unknown, 10=unmanaged.
                state = int(match.group(1))
                value = None if state in (0, 10) else state == 100
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            with self.lock:
                self.value = value
                self.checked_at = time.monotonic()
            if value != previous:
                LOG.info("Wi-Fi: %s", {True: "connected", False: "disconnected", None: "UNKNOWN: kiem tra nmcli/wlan0"}[value])
                previous = value
            self.stopping.wait(WIFI_POLL_SECONDS)

    def close(self):
        self.stopping.set()
        self.join(timeout=3)


class ModemError(Exception):
    pass


class ATModem:
    """AT text-mode pho bien; CAN doi chieu manual dung model SIM.
    ATD...; chi duoc chap nhan KHONG co nghia nguoi nhan da nghe may.
    +CMGS chi bao modem/network nhan SMS, KHONG phai delivery report.
    Chi SimAlertWorker so huu cong; KHONG chay minicom/PPP cung luc.
    """
    def __init__(self, port, stopping):
        self.port = port
        self.stopping = stopping

    def response(self, timeout, prompt=False, cancellable=True):
        deadline = time.monotonic() + timeout
        data = bytearray()
        while time.monotonic() < deadline:
            if cancellable and self.stopping.is_set():
                raise ModemError("Dang dung chuong trinh")
            chunk = self.port.read(min(max(self.port.in_waiting, 1), 512))
            if not chunk:
                continue
            data.extend(chunk)
            if len(data) > 32768:
                raise ModemError("Phan hoi modem vuot gioi han")
            text = data.decode("ascii", errors="replace")
            lines = [line.strip() for line in text.splitlines()]
            if any(line == "ERROR" or line.startswith(("+CME ERROR:", "+CMS ERROR:"))
                   or line in ("NO CARRIER", "BUSY", "NO ANSWER", "NO DIALTONE")
                   for line in lines):
                raise ModemError("Modem tra loi ERROR/loi mang/cuoc goi")
            if prompt and b">" in data:
                return text
            if not prompt and "OK" in lines:
                return text
        raise ModemError("Timeout cho phan hoi modem")

    def command(self, command, timeout=3, prompt=False, cancellable=True):
        # Xoa URC/phan hoi cu truoc LENH MOI, khong xoa giua CMGS prompt va body.
        self.port.reset_input_buffer()
        self.port.write((command + "\r").encode("ascii"))
        return self.response(timeout, prompt, cancellable)

    def prepare(self, deadline):
        while time.monotonic() < deadline and not self.stopping.is_set():
            try:
                self.command("AT", timeout=1)
                self.command("ATE0", timeout=1)
                reply = self.command("AT+CPIN?", timeout=2)
                if "+CPIN: READY" not in reply:
                    raise ModemError("SIM chua READY (kiem tra PIN/SIM)")
                registered = False
                for query in ("AT+CREG?", "AT+CEREG?"):
                    try:
                        reply = self.command(query, timeout=2)
                        # Dang ky home=1 hoac roaming=5.
                        if re.search(r"\+(?:CREG|CEREG):\s*\d+\s*,\s*[15](?:\s|,|$)", reply):
                            registered = True
                    except ModemError:
                        pass  # Mot so modem khong ho tro CEREG.
                if registered:
                    return
            except ModemError:
                pass
            self.stopping.wait(2)
        raise ModemError("Modem/SIM chua san sang hoac chua dang ky mang trong thoi han")

    def send_sms(self, phone, message):
        self.command("AT+CMGF=1")
        self.command('AT+CSCS="GSM"')
        self.command(f'AT+CMGS="{phone}"', timeout=5, prompt=True)
        self.port.write(message.encode("ascii") + b"\x1a")
        reply = self.response(timeout=60)
        if not re.search(r"\+CMGS:\s*\d+", reply):
            raise ModemError("Khong co +CMGS xac nhan SMS")
        LOG.info("Modem da chap nhan SMS; chua xac nhan dien thoai da nhan.")

    def call(self, phone):
        try:
            self.command(f"ATD{phone};", timeout=15)
            LOG.info("Modem chap nhan lenh goi; chua xac nhan nguoi nhan nghe may.")
            deadline = time.monotonic() + SIM_CALL_SECONDS
            buffer = b""
            while not self.stopping.is_set() and time.monotonic() < deadline:
                buffer = (buffer + self.port.read(min(max(self.port.in_waiting, 1), 512)))[-4096:]
                if any(value in buffer for value in (b"NO CARRIER", b"BUSY", b"NO ANSWER")):
                    break
        finally:
            try:
                self.command("ATH", timeout=2, cancellable=False)
            except Exception:
                LOG.warning("Khong xac nhan duoc lenh gac may ATH.")


class SimAlertWorker(threading.Thread):
    """Gui SMS truoc roi goi; chi 1 job dang cho/hoat dong, co cooldown.
    Khong tu gui lai SMS neu timeout sau Ctrl-Z vi co the da gui thanh cong.
    Su kien da nhan van duoc xu ly neu Wi-Fi hoi phuc; dismiss chi tat coi.
    """
    def __init__(self, phone):
        super().__init__(name="sim-alert", daemon=True)
        self.phone = phone
        self.stopping = threading.Event()
        self.jobs = queue.Queue(maxsize=1)
        self.lock = threading.Lock()
        self.pending = False
        self.last_accepted = float("-inf")

    def submit(self):
        now = time.monotonic()
        with self.lock:
            if self.pending or now - self.last_accepted < SIM_COOLDOWN_SECONDS:
                LOG.warning("Gom canh bao SIM: dang xu ly hoac trong cooldown %ss.", SIM_COOLDOWN_SECONDS)
                return False
            self.pending = True
            self.last_accepted = now
        self.jobs.put_nowait((now, datetime.now().astimezone().isoformat(timespec="seconds")))
        return True

    def run(self):
        try:
            import serial
        except ImportError:
            LOG.error("Thieu pyserial: python -m pip install pyserial")
            return
        while not self.stopping.is_set():
            try:
                created_at, event_time = self.jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if time.monotonic() - created_at > SIM_EVENT_TTL:
                    LOG.warning("Bo canh bao SIM qua cu.")
                    continue
                # Mo cong lai trong luc modem dang boot; KHONG retry SMS/cuoc goi.
                deadline = min(created_at + SIM_EVENT_TTL, time.monotonic() + SIM_SETUP_TIMEOUT)
                port = None
                while not self.stopping.is_set() and time.monotonic() < deadline:
                    try:
                        port = serial.Serial(SIM_PORT, SIM_BAUD, timeout=0.2,
                                             write_timeout=2, exclusive=True)
                        break
                    except (OSError, serial.SerialException):
                        self.stopping.wait(2)
                if port is None:
                    raise ModemError("Khong mo duoc UART SIM; kiem tra quyen/cong/nguon")
                with port:
                    modem = ATModem(port, self.stopping)
                    modem.prepare(deadline)
                    try:
                        modem.send_sms(self.phone, "CANH BAO TE NGA! WiFi mat ket noi. Kiem tra ngay. " + event_time)
                    except (ModemError, OSError):
                        LOG.exception("SMS loi/khong ro ket qua; KHONG tu gui lai de tranh trung.")
                        # ESC thoat text entry neu prompt/lenh bi gian doan.
                        port.write(b"\x1b")
                        self.stopping.wait(1)
                    if not self.stopping.is_set():
                        # Dong bo AT truoc khi goi, tranh lenh ATD bi coi la noi dung SMS.
                        modem.command("AT", timeout=3)
                        modem.call(self.phone)
            except Exception:
                LOG.exception("Canh bao SIM chua hoan tat; kiem tra modem/mang/dich vu.")
            finally:
                with self.lock:
                    self.pending = False

    def close(self):
        self.stopping.set()
        self.join(timeout=6)
        if self.is_alive():
            LOG.warning("SIM worker chua dung; kiem tra cong UART.")


def alert_via_sim_when_wifi_lost(wifi_connected, fall_detected, worker):
    """HAM 1: mat Wi-Fi + su kien nga -> gui SMS/goi o worker.
    KHONG kich PWR_EN_SIM; modem duoc cap nguon/khoi dong doc lap.
    wifi_connected=None: chua biet, KHONG gia dinh la mat mang.
    """
    if wifi_connected is not False:
        return False
    if fall_detected and worker is not None:
        if not worker.is_alive():
            LOG.error("SIM worker khong hoat dong; chua gui duoc canh bao.")
            return False
        return worker.submit()
    if fall_detected:
        LOG.warning("Mat Wi-Fi + te nga, nhung SIM chua co so dien thoai/da vo hieu hoa.")
    return False


# ================= HAM 2: INTERNET QUA SIM - DANG COMMENT =================
# CHI CHON MOT CHE DO. Hien tai giu SIM_ALERT_ENABLED=True, dung HAM 1.
# Khi chuyen sang Internet: dat SIM_ALERT_ENABLED=False, comment loi goi
# HAM 1 trong main; hoan thien HAM 2 va worker mang, roi moi bo comment
# khoi tao power_sim, loi goi HAM 2 va dong power_sim.off() trong main.
# Chi HAM 2 duoc kich PWR_EN_SIM len HIGH khi mat Wi-Fi.
# KHONG BO COMMENT CHI VI DA LAP SIM. Can biet model, APN va cach noi du lieu.
# UART + AT+CGATT/CGDCONT KHONG tu tao Internet cho he dieu han Raspberry Pi.
# Chi co UART thi can PPP (va modem ho tro), hoac CMUX de tach AT/data.
# PPP chiem cung /dev/serial0 -> KHONG the cho SimAlertWorker mo cong dong thoi.
# Can chon quyen so huu cong/CMUX hoac cong USB data rieng truoc khi bat ham nay.
# Neu dung USB QMI/MBIM/ECM thi cau hinh ModemManager/NetworkManager tuong ung.
# Tao va kiem thu profile mang di dong, DNS, route metric truoc khi goi ham.
# MQTT Paho se reconnect khi OS co duong Internet; chi publish network='sim'
# SAU KHI kiem tra that duong di toi broker qua SIM (hien van giu 'wifi' cu).
#
# def internet_via_sim_when_wifi_lost(wifi_connected, power_pin):
#     if wifi_connected is not False:
#         return False
#     power_pin.on()  # PWR_EN_SIM = HIGH; yeu cau kich mach ngoai
#     # CHUA SAN SANG: bo raise sau khi giai quyet quyen so huu UART va profile.
#     raise NotImplementedError("Can model SIM, APN, PPP/CMUX hoac USB data")
#     # Vi du neu DA tao profile NM ten 'sim-internet' va quan ly cong dung:
#     # subprocess.run(["nmcli", "connection", "up", "sim-internet"],
#     #                check=True, timeout=45)
#     # return True
#
# Loi goi trong main cung duoc comment; neu bat phai chay o worker rieng,
# khong de nmcli timeout 45s chan nut tat coi.


class RadarAdapter:
    """Noi ghep DU LIEU THAT vao model; khong tao du lieu gia.

    USB-UART chi la duong truyen. Chua co firmware/protocol, model va DSP
    nen khong the suy ra header, checksum, kieu IQ, shape, normalization.
    Dung lai dung DSP/train pipeline cua du an; khong thay bang reshape tuy y.

    Neu radar XM125 dung Exploration Server: dung acconeer.exptool.a121 va
    driver xm125.py hien co thay cho viec tu giai ma packet. KHONG de SDK va
    pySerial cung mo mot cong. Khi do can thay phan mo/read cong trong worker
    bang API cua driver. Khung pySerial hien tai danh cho firmware UART co
    giao thuc da biet, khong tu dong tuong thich voi moi firmware XM125.
    """
    def __init__(self, model_path):
        # [THUC TE 1] Nap model MOT LAN tai day.
        # Vi du CHI cho TorchScript (.pt da export bang torch.jit):
        # import torch
        # self.torch = torch
        # self.model = torch.jit.load(str(model_path), map_location="cpu")
        # self.model.eval()
        # self.reset()
        # BO/COMMENT raise ben duoi sau khi da trien khai.
        # File .pth/state_dict can tao dung kien truc truoc load_state_dict.
        # ONNX/TFLite can runtime khac; khong doi duoi file de thay dinh dang.
        raise NotImplementedError("Can trien khai nap model dung dinh dang.")

    def reset(self):
        # [THUC TE 2] Xoa buffer bytes, IQ, cua so, hidden state khi mat ket noi
        # hoac tat/bat he thong; khong noi du lieu hai phien thanh mot cua so.
        # self.rx_buffer = bytearray()
        # self.frames = collections.deque(maxlen=SO_FRAME_CUA_SO)
        raise NotImplementedError("Can reset bo dem parser va cua so model.")

    def configure(self, port):
        # [THUC TE 3] Gui lenh start/config, kiem tra ACK theo firmware radar.
        # port la serial.Serial da mo voi read timeout 0.1s, write timeout 1s.
        # Cau hinh range bin, sweeps/frame, frame rate PHAI trung luc train.
        # Neu firmware tu stream ngay: thay raise bang pass (chi khi da biet).
        # Khong dung sleep vo han / vong cho ACK khong timeout.
        raise NotImplementedError("Can cau hinh va start radar theo firmware.")

    def feed(self, data):
        # [THUC TE 4] Nhan bytes; tra [] neu chua du mot cua so hop le.
        # CAN GIU byte chua du frame cho lan goi sau; moi read KHONG phai 1 frame.
        # 1. Tach frame theo header/length, checksum, endian; gioi han buffer.
        # 2. Kiem tra frame counter/timestamp; reset cua so neu mat frame.
        # 3. IQ -> DSP -> cua so -> normalize/resize/channels DUNG nhu training.
        # 4. Chay model; chon dung chi so class fall.
        # Vi du TorchScript (chi khi input_tensor da dung shape/dtype):
        # with self.torch.inference_mode():
        #     output = self.model(input_tensor)
        # Neu output la 1 logit: sigmoid; nhieu logits: softmax + FALL_INDEX.
        # Neu output da la probability: KHONG sigmoid/softmax lan nua.
        # return [float(p_fall)]   # xac suat huu han trong [0, 1]
        # Khong tra 0.0 gia khi parser/inference loi; raise loi de bao disconnected.
        raise NotImplementedError("Can giai ma UART, DSP va suy luan model.")


def validate_real_config():
    if not ADAPTER_READY:
        raise ValueError("Che do that chua duoc cau hinh: hoan thien RadarAdapter, roi dat ADAPTER_READY=True.")
    if not isinstance(SERIAL_BAUD, int) or SERIAL_BAUD <= 0:
        raise ValueError("Can dien SERIAL_BAUD theo firmware radar.")
    path = Path(MODEL_PATH).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parent.parent / path
    if not MODEL_PATH or not path.is_file():
        raise ValueError("MODEL_PATH phai tro den file model that.")
    if not 0 <= CLEAR_THRESHOLD < FALL_THRESHOLD <= 1:
        raise ValueError("Nguong phai thoa 0 <= CLEAR_THRESHOLD < FALL_THRESHOLD <= 1.")
    if min(CONFIRM_WINDOWS, CLEAR_WINDOWS) < 1:
        raise ValueError("So cua so xac nhan phai >= 1.")
    return path


class FallGate:
    """Xac nhan lien tiep va chi 1 su kien cho moi dot nga.
    Sau dismiss, diem cao lien tuc KHONG bat coi lai. Chi tai vu trang sau
    CLEAR_WINDOWS cua so lien tiep <= CLEAR_THRESHOLD. Mat du lieu xoa dem
    xac nhan nhung KHONG tu tai vu trang dot nga da canh bao.
    """
    def __init__(self):
        self.latched = False
        self.clear_counts()

    def clear_counts(self):
        self.high_count = self.low_count = 0

    def update(self, probability):
        if self.latched:
            self.low_count = self.low_count + 1 if probability <= CLEAR_THRESHOLD else 0
            if self.low_count >= CLEAR_WINDOWS:
                self.latched = False
                self.clear_counts()
            return False
        self.high_count = self.high_count + 1 if probability >= FALL_THRESHOLD else 0
        if self.high_count >= CONFIRM_WINDOWS:
            self.latched = True
            self.clear_counts()
            return True
        return False


class RadarWorker(threading.Thread):
    """Chi worker so huu serial/model; KHONG cham GPIO hoac MQTT.
    Main loop lay ket qua qua queue; epoch loai ket qua cu sau tat/bat.
    """
    def __init__(self, model_path):
        super().__init__(name="radar-uart-model", daemon=True)
        self.model_path = model_path
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.enabled = True
        self.epoch = 0
        self.results = queue.Queue(maxsize=16)
        self.connected = False
        self.last_score = 0.0
        self.sequence = 0

    def set_enabled(self, enabled):
        with self.lock:
            if enabled != self.enabled:
                self.enabled = enabled
                self.epoch += 1
                self.connected = False
                self.last_score = 0.0

    def state(self):
        with self.lock:
            return self.enabled, self.epoch

    def healthy(self, now):
        with self.lock:
            return self.enabled and self.connected and now - self.last_score <= RESULT_MAX_AGE

    def run(self):
        try:
            import serial  # pip install pyserial; chi can khi bat che do that
            adapter = RadarAdapter(self.model_path)
        except Exception:
            LOG.exception("Khong nap duoc radar/model. Mo phong KHONG duoc bat thay the.")
            return
        while not self.stop_event.is_set():
            enabled, epoch = self.state()
            if not enabled:
                self.stop_event.wait(0.05)
                continue
            try:
                adapter.reset()
                # 8N1/khong flow control chi la cau hinh khung. Sua theo firmware.
                with serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=0.1,
                                   write_timeout=1, exclusive=True) as port:
                    adapter.configure(port)
                    last_bytes = time.monotonic()
                    while not self.stop_event.is_set() and self.state() == (True, epoch):
                        data = port.read(min(max(port.in_waiting, 1), 4096))
                        if not data:
                            if time.monotonic() - last_bytes > STREAM_TIMEOUT:
                                raise TimeoutError("Radar khong gui du lieu UART.")
                            continue
                        received_at = time.monotonic()
                        last_bytes = received_at
                        for probability in adapter.feed(data):
                            probability = float(probability)
                            if not math.isfinite(probability) or not 0 <= probability <= 1:
                                raise ValueError("Model phai tra p_fall huu han trong [0, 1].")
                            # Timestamp truoc inference: ket qua xu ly qua cham se bi loai.
                            with self.lock:
                                if not self.enabled or self.epoch != epoch:
                                    break
                                self.connected = True
                                self.last_score = received_at
                                self.sequence += 1
                                item = (epoch, self.sequence, received_at, probability)
                            try:
                                self.results.put_nowait(item)
                            except queue.Full:
                                try:
                                    self.results.get_nowait()
                                except queue.Empty:
                                    pass
                                self.results.put_nowait(item)
            except Exception:
                LOG.exception("Radar/model loi; dong cong, thu lai sau 5 giay.")
            finally:
                with self.lock:
                    self.connected = False
            self.stop_event.wait(5)

    def close(self):
        self.stop_event.set()
        self.join(timeout=2)
        if self.is_alive():
            LOG.warning("Worker chua dung: kiem tra timeout/inference cua adapter.")


class ReleaseButton:
    """Chi phat su kien sau mot chu ky nhan-roi-nha da chong doi."""
    def __init__(self, high, now):
        self.raw_high = self.stable_high = high
        self.armed = False
        self.changed_at = now

    def update(self, high, now):
        if high != self.raw_high:
            self.raw_high = high
            self.changed_at = now
        if now - self.changed_at < DEBOUNCE_SECONDS or self.stable_high == self.raw_high:
            return False
        self.stable_high = self.raw_high
        if not self.stable_high:
            self.armed = True
            return False
        released = self.armed
        self.armed = False
        return released


class Controller:
    def __init__(self, relay, red=None, green=None, device_id=DEVICE_ID):
        self.relay, self.red, self.green = relay, red, green
        self.system_on = True
        self.radar_connected = SIMULATION_MODE
        self.alarm_on = False
        self.fall_sequence = 0  # moi su kien te nga tang mot lan
        self.commands = queue.Queue(maxsize=8)
        self.falls = queue.Queue(maxsize=16)
        self.ready = threading.Event()
        self.dirty = threading.Event()
        self.dirty.set()
        self.last_state_attempt = -1.0
        self.pending_fall = False
        self.device_id = device_id
        # MQTT callback chi dua state vao queue; main loop so huu state/ACK/GPIO.
        self.alert_states = queue.Queue(maxsize=16)
        self.alert_state = None
        self.pending_ack = None
        self.ack_info = None
        self.last_ack_attempt = float("-inf")
        self.ack_wait_until = None
        self.subscribe_mid = None
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"RPI4-{uuid.getnode():012X}",
            protocol=mqtt.MQTTv311,
            clean_session=True,
        )
        self.client.will_set("system/availability", "offline", qos=1, retain=True)
        self.client.max_queued_messages_set(32)
        self.client.reconnect_delay_set(min_delay=5, max_delay=5)
        self.client.on_connect = self.on_connect
        self.client.on_connect_fail = self.on_connect_fail
        self.client.on_subscribe = self.on_subscribe
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def enqueue(self, command):
        try:
            self.commands.put_nowait(command)
        except queue.Full:
            LOG.warning("Hang doi lenh day; hay gui lai lenh.")

    def on_connect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()
        if reason_code.is_failure:
            LOG.warning("MQTT tu choi ket noi: %s", reason_code)
            return
        rc, self.subscribe_mid = client.subscribe([
            ("app/control/power", 1),
            ("app/control/alert", 1),
            ("app/control/network", 1),
            (ALERT_STATE_TOPIC, 1),
        ])
        if rc != mqtt.MQTT_ERR_SUCCESS:
            LOG.error("Khong gui duoc SUBSCRIBE: %s", rc)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if mid != self.subscribe_mid:
            return
        if len(reason_codes) != 4 or any(code.is_failure for code in reason_codes):
            LOG.error("Broker tu choi subscribe. Kiem tra quyen truy cap topic.")
            return
        self.dirty.set()
        self.ready.set()
        LOG.info("MQTT da ket noi va dang ky du 4 topic; device_id=%s.", self.device_id)

    def on_connect_fail(self, client, userdata):
        LOG.warning("Chua ket noi duoc broker; se thu lai sau 5 giay.")

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()
        LOG.info("MQTT ngat ket noi: %s", reason_code)

    def on_message(self, client, userdata, message):
        # JSON state dai hon 32 byte: xu ly TRUOC gioi han lenh ESP32 cu.
        # Cho phep retained state de dong bo sau khi Pi ket noi lai.
        if message.topic == ALERT_STATE_TOPIC:
            if len(message.payload) > 4096:
                return
            try:
                state = json.loads(message.payload.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return
            if (not isinstance(state, dict)
                    or type(state.get("version")) is not int or state["version"] != 1
                    or state.get("device_id") != self.device_id
                    or type(state.get("revision")) is not int or state["revision"] < 0
                    or type(state.get("active")) is not bool
                    or (state["active"] and (not isinstance(state.get("alert_id"), str)
                                            or not state["alert_id"]))
                    or (state.get("alert_id") is not None
                        and not isinstance(state["alert_id"], str))):
                LOG.warning("Bo qua alert_state sai dinh dang/device_id.")
                return
            try:
                self.alert_states.put_nowait(state)
            except queue.Full:
                try:
                    self.alert_states.get_nowait()
                except queue.Empty:
                    pass
                self.alert_states.put_nowait(state)
            return
        if len(message.payload) > 32:
            return
        try:
            value = message.payload.decode("utf-8").strip().lower()
        except UnicodeDecodeError:
            return
        if message.topic == "app/control/power":
            if value in ("1", "on"):
                self.enqueue("on")
            elif value in ("0", "off"):
                self.enqueue("off")
        elif message.topic == "app/control/alert" and value == "dismiss":
            self.enqueue("silence")
        elif message.topic == "app/control/network":
            if value == "wifi":
                self.dirty.set()
            else:
                LOG.info("Ban nay dung Wi-Fi; khong xac nhan chuyen sang SIM.")

    def process_commands(self):
        self.process_alert_states()
        for _ in range(8):
            try:
                command = self.commands.get_nowait()
            except queue.Empty:
                break
            if command == "silence":
                self.silence()
            elif command in ("on", "off"):
                powered = command == "on"
                if self.system_on != powered:
                    self.system_on = powered
                    if not powered:
                        self.alarm_on = False
                    self.dirty.set()
                    LOG.info("He thong %s", "BAT" if powered else "TAT")

    def set_radar_connected(self, connected):
        if self.radar_connected != connected:
            self.radar_connected = connected
            self.dirty.set()

    def trigger_fall(self):
        """Diem tich hop radar sau nay; goi tu vong lap dieu khien chinh."""
        if not self.system_on:
            return
        # Mot lan nga moi khong duoc thua huong yeu cau ACK chua co ID.
        self.ack_wait_until = None
        self.alarm_on = True
        self.fall_sequence += 1
        try:
            self.falls.put_nowait(1)
        except queue.Full:
            LOG.warning("Hang doi te nga day; coi van dang bao.")
        LOG.info("Phat hien/mo phong te nga: bat coi.")

    def silence(self, acknowledge=False):
        had_alarm = self.alarm_on
        self.alarm_on = False
        LOG.info("Tat coi; he thong van giu trang thai bat/tat hien tai.")
        if acknowledge:
            self.process_alert_states()
            if self.alert_state is not None and self.alert_state["active"]:
                # Bridge gom cac raw fall khi active thanh cung mot canh bao.
                # Bo cac raw fall chua gui TRUOC lan nhan nay, de chung khong
                # toi sau ACK va vo tinh mo lai canh bao vua duoc xac nhan.
                # Su kien nga MOI sau lan nhan van duoc gui binh thuong.
                self.pending_fall = False
                for _ in range(16):
                    try:
                        self.falls.get_nowait()
                    except queue.Empty:
                        break
                self.queue_hardware_ack(self.alert_state)
            elif had_alarm:
                # Raw fall='1' chua co ID; chi bridge co quyen cap ID.
                # Cho ngan cho ca nhan nut ngay sau f, khong cho vo han de
                # tranh mot lan nhan cu vo tinh xac nhan lan nga tuong lai.
                self.ack_wait_until = time.monotonic() + ACK_STATE_WAIT_SECONDS
                LOG.warning("Chua co ID canh bao; cho bridge toi da %.0fs de gui ACK.",
                            ACK_STATE_WAIT_SECONDS)
            else:
                LOG.info("Khong co canh bao active da dong bo de ACK.")

    def queue_hardware_ack(self, state):
        ack = {"version": 1, "device_id": self.device_id,
               "alert_id": state["alert_id"], "revision": state["revision"]}
        self.ack_wait_until = None
        if self.pending_ack == ack:
            return
        self.pending_ack = ack
        self.ack_info = None
        self.last_ack_attempt = float("-inf")
        LOG.info("Da xep ACK phan cung: %s revision=%s; cho bridge xac nhan.",
                 ack["alert_id"], ack["revision"])

    def process_alert_states(self):
        for _ in range(16):
            try:
                state = self.alert_states.get_nowait()
            except queue.Empty:
                break
            old = self.alert_state
            if old is not None and state["revision"] <= old["revision"]:
                # Revision cua database bridge tang don dieu. Duplicate/stale
                # khong duoc ghi de ID moi. Neu xoa DB bridge, khoi dong lai Pi.
                continue
            self.alert_state = state
            LOG.info("Bridge state: active=%s alert_id=%s revision=%s",
                     state["active"], state["alert_id"], state["revision"])
            ack = self.pending_ack
            if ack is not None and state["revision"] > ack["revision"]:
                if state["alert_id"] == ack["alert_id"] and not state["active"]:
                    LOG.info("Bridge da xac nhan ACK; da dung lap FCM cho canh bao %s.",
                             ack["alert_id"])
                else:
                    LOG.info("Bridge da chuyen trang thai; huy ACK cu, khong ACK canh bao moi.")
                self.pending_ack = None
                self.ack_info = None
            # State inactive tu app khong tu bat coi lai. Lenh dismiss cu
            # van duoc xu ly o process_commands, khong tao vong lap ACK.
        if self.ack_wait_until is not None:
            if time.monotonic() >= self.ack_wait_until:
                self.ack_wait_until = None
                LOG.warning("Het han cho ID bridge. Coi da tat; can nhan nut/s lai sau khi dong bo de dung FCM.")
            elif self.alert_state is not None and self.alert_state["active"]:
                self.queue_hardware_ack(self.alert_state)

    def service_ack(self, now):
        if self.pending_ack is None or not self.ready.is_set():
            return
        if now - self.last_ack_attempt < ACK_RETRY_SECONDS:
            return
        # Khong cho mang trong main loop; nut/relay van dap ung ngay.
        # PUBACK chi xac nhan broker, KHONG phai bridge da dung FCM.
        if self.ack_info is not None:
            try:
                if not self.ack_info.is_published():
                    return  # Paho tu retransmit QoS1 khi ket noi lai.
            except (RuntimeError, ValueError):
                # MQTTMessageInfo co the giu rc=NO_CONN sau reconnect.
                # Gui lai CUNG ID/revision; bridge xu ly ACK trung an toan.
                pass
            self.ack_info = None
        self.last_ack_attempt = now
        info = self.client.publish(HARDWARE_ACK_TOPIC,
                                   json.dumps(self.pending_ack), qos=1, retain=False)
        if info.rc in (mqtt.MQTT_ERR_SUCCESS, mqtt.MQTT_ERR_NO_CONN):
            # QoS1 duoc Paho giu trong queue ca khi socket vua mat ket noi.
            self.ack_info = info
            LOG.info("Da dua ACK vao MQTT; dang cho state xac nhan tu bridge.")
        else:
            LOG.warning("Chua gui duoc ACK (rc=%s); se thu lai.", info.rc)

    def update_outputs(self):
        self.relay.value = self.system_on and self.alarm_on
        if self.red is not None:
            self.red.value = self.system_on and self.alarm_on
        if self.green is not None:
            self.green.value = self.system_on and not self.alarm_on

    def publish(self, topic, value, retain):
        # Giu QoS 0 nhu PubSubClient.publish trong code goc.
        return self.client.publish(topic, value, qos=0, retain=retain).rc == mqtt.MQTT_ERR_SUCCESS

    def service_mqtt(self, now):
        self.service_ack(now)
        if not self.ready.is_set():
            return
        if self.dirty.is_set():
            if now - self.last_state_attempt < 0.5:
                return
            self.last_state_attempt = now
            # Xoa TRUOC khi gui de khong lam mat yeu cau moi tu MQTT thread.
            self.dirty.clear()
            success = (
                self.publish("system/availability", "online", True)
                and self.publish("system/power", "1" if self.system_on else "0", True)
                and self.publish("system/radar_status", "connected" if self.system_on and self.radar_connected else "disconnected", True)
                and self.publish("system/network", "wifi", True)
            )
            if not success:
                self.dirty.set()
                return
        if self.dirty.is_set() or not self.ready.is_set():
            return
        if not self.pending_fall:
            try:
                self.falls.get_nowait()
                self.pending_fall = True
            except queue.Empty:
                return
        if self.publish("radar/fall_alert", "1", False):
            self.pending_fall = False
            LOG.info("Da dua ban tin te nga vao MQTT (QoS 0).")

    def start(self, broker, port):
        self.client.connect_async(broker, port, keepalive=15)
        self.client.loop_start()

    def stop(self):
        # Tat GPIO truoc khi cho mang.
        self.alarm_on = False
        self.relay.off()
        if self.red is not None:
            self.red.off()
        if self.green is not None:
            self.green.off()
        try:
            if self.client.is_connected():
                info = self.client.publish("system/availability", "offline", qos=1, retain=True)
                info.wait_for_publish(timeout=2)
        except (RuntimeError, ValueError):
            LOG.exception("Khong xac nhan duoc ban tin offline.")
        finally:
            self.client.disconnect()
            self.client.loop_stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker", default=BROKER)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--device-id", default=DEVICE_ID, help="Phai trung device-id cua bridge (mac dinh pi-01)")
    parser.add_argument("--keyboard", action="store_true", help="f/s/q + Enter")
    parser.add_argument("--leds", action="store_true", help="Bat LED roi BCM24/25")
    parser.add_argument("--active-low", action="store_true", default=RELAY_ACTIVE_LOW)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
    model_path = validate_real_config() if not SIMULATION_MODE else None
    phone = SIM_PHONE.strip()
    if phone and not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise ValueError("SIM_PHONE phai dang quoc te, vi du +84..., chi dau + va chu so")
    if SIM_BAUD <= 0:
        raise ValueError("SIM_BAUD phai > 0")
    if not phone or not SIM_ALERT_ENABLED:
        LOG.warning("Goi/SMS SIM chua bat: dien SIM_PHONE va SIM_ALERT_ENABLED=True. PWR_EN_SIM khong duoc su dung trong che do nay.")
    stopped = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    with ExitStack() as stack:
        relay = stack.enter_context(OutputDevice(RELAY_PIN, active_high=not args.active_low, initial_value=False))
        fall_input = stack.enter_context(Button(FALL_SIM_PIN, pull_up=True, bounce_time=None)) if SIMULATION_MODE else None
        silence_input = stack.enter_context(Button(BUTTON_PIN, pull_up=True, bounce_time=None))
        red = stack.enter_context(LED(RED_LED_PIN)) if args.leds else None
        green = stack.enter_context(LED(GREEN_LED_PIN)) if args.leds else None
        # CHI BO COMMENT khi chuyen sang che do INTERNET QUA SIM da hoan thien:
        # power_sim = stack.enter_context(OutputDevice(PWR_EN_SIM, active_high=True, initial_value=False))
        wifi = WifiMonitor()
        sim_worker = SimAlertWorker(phone) if phone and SIM_ALERT_ENABLED else None
        app = Controller(relay, red, green, device_id=args.device_id)
        now = time.monotonic()
        fall_button = ReleaseButton(not fall_input.is_pressed, now) if fall_input is not None else None
        silence_button = ReleaseButton(not silence_input.is_pressed, now)
        keyboard = args.keyboard
        radar = RadarWorker(model_path) if not SIMULATION_MODE else None
        gate = FallGate()
        previous_power = app.system_on
        last_sequence = None
        last_result_time = None
        last_fall_sequence = 0
        try:
            wifi.start()
            if sim_worker is not None:
                sim_worker.start()
            app.update_outputs()
            app.start(args.broker, args.port)
            if radar is not None:
                radar.start()
            LOG.info("Che do %s; relay BCM%s; nut tat coi BCM%s.",
                     "MO PHONG" if SIMULATION_MODE else "RADAR THAT", RELAY_PIN, BUTTON_PIN)
            while not stopped.is_set():
                now = time.monotonic()
                app.process_commands()
                # MO PHONG CU: giu nguyen, tu vo hieu hoa khi SIMULATION_MODE=False.
                fall_released = fall_button.update(not fall_input.is_pressed, now) if fall_button is not None else False
                # THUC TE: sau khi hoan thien adapter, chi doi cong tac dau file.
                if radar is not None:
                    if previous_power != app.system_on:
                        radar.set_enabled(app.system_on)
                        gate = FallGate()
                        last_sequence = last_result_time = None
                        previous_power = app.system_on
                    healthy = radar.healthy(now)
                    app.set_radar_connected(healthy)
                    if not healthy:
                        gate.clear_counts()
                    enabled, epoch = radar.state()
                    for _ in range(16):
                        try:
                            result_epoch, seq, received_at, probability = radar.results.get_nowait()
                        except queue.Empty:
                            break
                        if (not enabled or not healthy or result_epoch != epoch
                                or now - received_at > RESULT_MAX_AGE):
                            gate.clear_counts()
                            continue
                        if ((last_sequence is not None and seq != last_sequence + 1)
                                or (last_result_time is not None and received_at - last_result_time > RESULT_MAX_AGE)):
                            gate.clear_counts()
                        last_sequence, last_result_time = seq, received_at
                        if gate.update(probability):
                            LOG.info("Model xac nhan te nga, p_fall=%.3f", probability)
                            app.trigger_fall()
                silence_released = silence_button.update(not silence_input.is_pressed, now)
                if fall_released:
                    app.trigger_fall()
                if silence_released:
                    app.silence(acknowledge=True)
                if keyboard and select.select([sys.stdin], [], [], 0)[0]:
                    line = sys.stdin.readline()
                    if not line:
                        keyboard = False
                    elif line.strip().lower() == "f":
                        if SIMULATION_MODE:
                            app.trigger_fall()
                        else:
                            LOG.info("Phim f bi khoa trong che do radar that.")
                    elif line.strip().lower() == "s":
                        app.silence(acknowledge=True)
                    elif line.strip().lower() == "q":
                        stopped.set()
                app.update_outputs()
                new_fall = app.fall_sequence != last_fall_sequence
                last_fall_sequence = app.fall_sequence
                # Canh bao duoc quyet dinh theo Wi-Fi, khong theo MQTT ready.
                # Neu chi broker loi nhung Wi-Fi van connected thi KHONG goi SIM.
                wifi_connected = wifi.snapshot()
                alert_via_sim_when_wifi_lost(wifi_connected, new_fall, sim_worker)
                if new_fall and wifi_connected is None:
                    LOG.warning("Chua biet trang thai Wi-Fi; canh bao nay chi co coi/MQTT, kiem tra nmcli.")
                # HAM 2 CHUA BAT: sau nay giao cho worker mang rieng.
                # internet_via_sim_when_wifi_lost(wifi_connected, power_sim)
                app.service_mqtt(now)
                stopped.wait(0.005)
        finally:
            app.stop()  # tat relay truoc khi cho worker
            if sim_worker is not None and sim_worker.ident is not None:
                sim_worker.close()
            if wifi.ident is not None:
                wifi.close()
            # CHI BO COMMENT cung khoi tao power_sim trong che do INTERNET:
            # power_sim.off()  # LOW khi thoat; can xu ly shutdown modem dung.
            if radar is not None and radar.ident is not None:
                radar.close()


if __name__ == "__main__":
    main()

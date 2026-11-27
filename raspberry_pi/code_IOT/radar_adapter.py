"""CHƯA TRIỂN KHAI radar/model thật — giữ ví dụ dưới dạng comment.
Sửa bốn hàm dưới đây theo firmware XM125, DSP và model đã huấn luyện.
Không tự sinh dữ liệu hoặc đoán định dạng model. Mô phỏng ở simulation.py.
Sau khi làm xong mới đổi SIMULATION_MODE/ADAPTER_READY trong config.py.
"""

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

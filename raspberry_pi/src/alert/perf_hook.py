"""Mốc thời gian sự kiện mạng cho <tên>_events.csv (src/perf.py).

Các thread network/MQTT/SIM gọi emit(); chỉ khi AlertManager đang ghi bản ghi (perf_events=True)
mới có sink, còn lại emit() không làm gì. Sink chỉ đặt bản tin vào queue, không bao giờ chặn.
"""
_sink = None


def set_sink(sink):
    global _sink
    _sink = sink


def emit(name, detail=''):
    sink = _sink
    if sink is not None:
        try:
            sink(name, detail)
        except Exception:   # ghi hiệu năng không được làm hỏng đường gửi cảnh báo
            pass

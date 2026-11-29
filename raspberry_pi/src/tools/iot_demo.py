"""Demo f/s/w/r/q dùng đúng các service core 2 của pipeline thật (không radar/model).
Mặc định chỉ in ra màn hình; phần cứng/mạng phải bật rõ ràng bằng --gpio/--mqtt.
--gpio còn dùng nút BCM27 để giả lập ngã. Muốn chạy đủ GPIO+MQTT+SIM theo config:
đặt SIMULATION_MODE=True trong src/config.py rồi chạy python -m src.main --keyboard.
"""
import argparse
import logging
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = 'src.tools'

from ..main import add_alert_arguments, make_alert_options, run_simulation


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s: %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keyboard', action='store_true', help='f/s/w/r/q + Enter; BCM27 also simulates falls with --gpio')
    add_alert_arguments(parser)
    args = parser.parse_args()
    options = make_alert_options(args, parser)
    if options['gpio']:
        options['fall_pin'] = 27
    print('SIMULATION ONLY: f=fall, s=silence/ACK, q=quit. Hardware/network require explicit flags.', flush=True)
    run_simulation(options, args.keyboard)


if __name__ == '__main__':
    main()

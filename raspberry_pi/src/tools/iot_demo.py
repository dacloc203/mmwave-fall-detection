"""Explicit f/s/q demo using the same core-2 services as the real radar pipeline."""
import argparse
import logging
from pathlib import Path
import queue
import sys
import threading

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = 'src.tools'

from ..main import add_alert_arguments, make_alert_options
from ..workers import make_alert_manager


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s: %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keyboard', action='store_true', help='f/s/q + Enter; BCM27 also simulates falls with --gpio')
    add_alert_arguments(parser)
    args = parser.parse_args()
    options = make_alert_options(args, parser)
    manager = make_alert_manager(options, watchdog_sec=None, allow_simulated_falls=True)
    incoming, reports = queue.Queue(), queue.Queue()

    def keyboard():
        for line in sys.stdin:
            command = line.strip().lower()
            if command == 'f':
                manager.post_command('fall')
            elif command == 's':
                manager.post_command('silence', acknowledge=True)
            elif command == 'q':
                break
        manager.post_command('stop')

    if args.keyboard:
        threading.Thread(target=keyboard, name='demo-keyboard', daemon=True).start()
    print('SIMULATION ONLY: f=fall, s=silence/ACK, q=quit. Hardware/network require explicit flags.', flush=True)
    manager.run(incoming, reports)
    while not reports.empty():
        msg = reports.get_nowait()
        if msg[0] == 'error':
            raise RuntimeError(msg[1])


if __name__ == '__main__':
    main()

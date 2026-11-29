#!/usr/bin/env python3
"""Cài helper kiểm tra Internet qua đúng Wi-Fi, không sửa APN/PPP hiện có.
Chạy một lần: sudo python3 src/tools/setup_wifi_probe.py --user pi --interface wlan0
Không chạy main.py bằng sudo. Helper chỉ được phép chạy với lệnh cố định.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import tempfile

# Helper tự chứa, chỉ thư viện chuẩn; không import code trong thư mục user pi.
HELPER_SOURCE = r'''#!/usr/bin/python3 -I
"""Helper root-owned: chỉ kiểm tra TLS qua một interface cố định.
Không nhận địa chỉ từ người dùng, không đổi route, DNS, GPIO, UART hay APN.
"""
import concurrent.futures
import errno
import json
import socket
import ssl
import sys
import time

INTERFACE = 'wlan0'  # Installer thay bằng interface đã chọn.
TARGETS = (('1.1.1.1', 'one.one.one.one'), ('8.8.8.8', 'dns.google'))
TIMEOUT = 3.0


def probe_one(address, hostname):
    deadline = time.monotonic() + TIMEOUT
    try:
        context = ssl.create_default_context()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as raw:
            # BẮT BUỘC bind interface; bind IP nguồn đơn thuần chưa đủ.
            # Nếu bind thất bại: báo unknown, tuyệt đối không thử route mặc định.
            try:
                raw.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE,
                               INTERFACE.encode('ascii') + b'\0')
            except OSError as exc:
                return {'status': 'unknown', 'target': address,
                        'detail': 'bind-interface: ' + str(exc)}
            raw.settimeout(max(0.01, deadline - time.monotonic()))
            raw.connect((address, 443))
            raw.settimeout(max(0.01, deadline - time.monotonic()))
            with context.wrap_socket(raw, server_hostname=hostname) as secure:
                # Bắt tay TLS xác minh chứng chỉ thành công; không cần DNS hệ thống.
                return {'status': 'online', 'target': address,
                        'source': secure.getsockname()[0]}
    except ssl.SSLCertVerificationError as exc:
        # Có thể đồng hồ/CA sai hoặc captive portal; chưa thể kết luận WAN mất.
        return {'status': 'unknown', 'target': address, 'detail': str(exc)}
    except OSError as exc:
        if exc.errno in (errno.EPERM, errno.EACCES, errno.EMFILE, errno.ENFILE):
            status = 'unknown'
        else:
            status = 'offline'
        return {'status': status, 'target': address, 'detail': str(exc)}
    except Exception as exc:
        return {'status': 'unknown', 'target': address, 'detail': str(exc)}


def check():
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(probe_one, *target) for target in TARGETS]
        results = [future.result() for future in futures]
    statuses = [item['status'] for item in results]
    # Một đích thành công là đủ. Chỉ coi thất bại khi CẢ HAI đích đều offline.
    status = ('online' if 'online' in statuses else
              'offline' if all(s == 'offline' for s in statuses) else 'unknown')
    return {'version': 1, 'interface': INTERFACE, 'status': status, 'results': results}


def main():
    if len(sys.argv) != 1:
        raise SystemExit('Helper không nhận tham số.')
    print(json.dumps(check(), ensure_ascii=True))


if __name__ == '__main__':
    main()
'''
HELPER_PATH = '/usr/local/libexec/pi-wifi-probe.py'
SUDOERS_PATH = '/etc/sudoers.d/pi-wifi-probe'
SYSCTL_PATH = '/etc/sysctl.d/90-pi-wifi-probe.conf'


def generated_files(user, interface):
    helper = HELPER_SOURCE.replace("INTERFACE = 'wlan0'", 'INTERFACE = ' + repr(interface), 1)
    sudoers = (f'# Chỉ helper cố định, không nhận đối số thêm; Python isolated mode.\n'
               f'{user} ALL=(root) NOPASSWD: /usr/bin/python3 -I {HELPER_PATH}\n')
    sysctl = (f'# Cho phép hồi đáp qua Wi-Fi khi default route đang đi PPP.\n'
              f'# Loose reverse-path filtering, chỉ trên {interface}; không tắt toàn bộ.\n'
              f'net.ipv4.conf.{interface}.rp_filter = 2\n')
    return {HELPER_PATH: (helper, 0o644), SUDOERS_PATH: (sudoers, 0o440),
            SYSCTL_PATH: (sysctl, 0o644)}


def write_root_file(path, content, mode, stamp):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Các file trong sudoers/root helper không được nằm dưới thư mục user có thể sửa.
    for parent in (path.parent, *path.parent.parents):
        info = parent.stat()
        if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o022:
            raise RuntimeError(f'Thư mục phải thuộc root và không cho group/other ghi: {parent}')
    if path.is_symlink():
        raise RuntimeError(f'Từ chối ghi lên symlink: {path}')
    if path.exists():
        backup = path.with_name(path.name + '.bak-' + stamp)
        shutil.copy2(path, backup)
        print('Sao lưu:', backup)
    fd, tempname = tempfile.mkstemp(prefix='.pi-wan-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as output:
            output.write(content)
        os.chown(tempname, 0, 0)
        os.chmod(tempname, mode)
        os.replace(tempname, path)
    finally:
        if os.path.exists(tempname):
            os.unlink(tempname)
    print('Đã ghi:', path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user', default='pi')
    parser.add_argument('--interface', default='wlan0')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Dùng sudo python3 để chạy bộ cài này một lần.')
    if not re.fullmatch(r'[a-z_][a-z0-9_-]*', args.user):
        parser.error('Tên user không hợp lệ.')
    pwd.getpwnam(args.user)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,15}', args.interface):
        parser.error('Tên interface không hợp lệ.')
    kernel_setting = Path('/proc/sys/net/ipv4/conf') / args.interface / 'rp_filter'
    if not kernel_setting.exists():
        parser.error('Không tìm thấy interface; kiểm tra ip link show.')
    visudo = shutil.which('visudo')
    if not visudo or not Path('/usr/bin/python3').exists():
        parser.error('Thiếu sudo/visudo hoặc /usr/bin/python3.')
    # Kiểm tra CA/TLS sẵn có, không gửi mạng và không sửa gói nào.
    check = subprocess.run(['/usr/bin/python3', '-I', '-c',
                             'import ssl; print(ssl.create_default_context().cert_store_stats()["x509_ca"])'],
                            check=True, capture_output=True, text=True)
    if int(check.stdout.strip()) == 0:
        parser.error('Chưa có CA. Cài sudo apt install ca-certificates rồi chạy lại.')
    files = generated_files(args.user, args.interface)
    with tempfile.TemporaryDirectory(prefix='pi-wan-check-') as tmp:
        path = Path(tmp) / 'sudoers'
        path.write_text(files[SUDOERS_PATH][0])
        subprocess.run([visudo, '-cf', str(path)], check=True)
    compile(files[HELPER_PATH][0], HELPER_PATH, 'exec')
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    original = kernel_setting.read_text().strip()
    backup_dir = Path('/var/lib/pi-wifi-probe')
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    original_file = backup_dir / ('original-' + args.interface + '.json')
    if not original_file.exists():
        write_root_file(original_file, json.dumps({'interface': args.interface,
                        'rp_filter': original}) + '\n', 0o600, stamp)
    for path, (content, mode) in files.items():
        write_root_file(path, content, mode, stamp)
    kernel_setting.write_text('2\n')
    print('Đã đặt rp_filter=2 trên', args.interface, '(giá trị trước:', original + ').')
    print('Xong. Không thay APN, DNS, route, GPIO hoặc service PPP.')
    print('Thoát sudo; kiểm tra dưới user pi bằng lệnh:')
    print('sudo -n /usr/bin/python3 -I ' + HELPER_PATH)
    print('Khi Wi-Fi có Internet, kết quả cần có status=online và interface=' + args.interface)


if __name__ == '__main__':
    main()
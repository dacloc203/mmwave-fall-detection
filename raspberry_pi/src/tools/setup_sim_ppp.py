#!/usr/bin/env python3
"""Cài PPP A7680C UART cho Pi. Chạy bằng sudo, chỉ khi chương trình IoT đã dừng.
Ví dụ: sudo python3 src/tools/setup_sim_ppp.py --apn APN_THAT --user pi
APN_THAT phải thay bằng APN Internet do nhà mạng cung cấp.
KHÔNG chạy file này mỗi lần khởi động. Không tác động GPIO/PWR_EN_SIM.
Chỉ tạo cấu hình; KHÔNG tự quay số, không tự bật service lúc boot.
"""
import argparse
import datetime
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import tempfile

SERVICE = 'pi-sim-ppp.service'


def run(args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def make_files(apn, baud, user, resolver, pppd, chat, ip, resolvectl, resolvconf):
    """Hàm thuần để có thể kiểm tra cấu hình mà không sửa hệ thống."""
    connect = r'''TIMEOUT 5
# Thoát data mode nếu lần trước bị ngắt không sạch; rồi đồng bộ lại AT.
'' '\d\d+++\d\d\c'
'' ATH
OK-AT-OK ATE0
ABORT ERROR
ABORT 'NO CARRIER'
ABORT BUSY
ABORT 'NO DIALTONE'
OK 'AT+IFC=0,0'
OK 'AT+CGDCONT=1,"IP","@APN@"'
TIMEOUT 90
OK 'ATD*99***1#'
CONNECT '\c'
'''.replace('@APN@', apn)
    disconnect = r'''TIMEOUT 5
'' '\d\d+++\d\d\c'
'' ATH
OK '\c'
'''
    peer = f'''# Sinh bởi setup_sim_ppp.py. Không dùng đồng thời với sim_alert.py.
/dev/serial0
{baud}
local
nocrtscts
lock
noauth
noipdefault
ipcp-accept-local
ipcp-accept-remote
nodefaultroute
usepeerdns
ifname ppp-sim
nodetach
persist
maxfail 0
holdoff 10
lcp-echo-interval 30
lcp-echo-failure 3
hide-password
logfd 2
connect "{chat} -s -S -v -f /etc/chatscripts/pi-sim-connect"
disconnect "{chat} -s -S -v -f /etc/chatscripts/pi-sim-disconnect"
ip-up-script /usr/local/libexec/pi-sim-ip-up
ip-down-script /usr/local/libexec/pi-sim-ip-down
'''
    up = f'''#!/bin/sh
# pppd cung cấp $1=interface và DNS1/DNS2 từ usepeerdns.
[ "$1" = "ppp-sim" ] || exit 0
# Không xóa hay thay route Wi-Fi/LAN hiện có.
{ip} -4 route add default dev "$1" metric 5 || {{
    echo "Không thêm được default route PPP metric 5; kiểm tra ip -4 route." >&2
    exit 1
}}
if [ -z "$DNS1$DNS2" ]; then
    echo "PPP không cấp DNS; IPv4 trực tiếp có thể chạy nhưng tên miền chưa dùng được." >&2
    exit 0
fi
'''
    down = f'''#!/bin/sh
[ "$1" = "ppp-sim" ] || exit 0
{ip} -4 route del default dev "$1" metric 5 2>/dev/null || true
'''
    if resolver == 'resolved':
        up += f'''set -- "$1"
[ -n "$DNS1" ] && set -- "$@" "$DNS1"
[ -n "$DNS2" ] && set -- "$@" "$DNS2"
{resolvectl} dns "$@"
{resolvectl} domain ppp-sim '~.'
{resolvectl} default-route ppp-sim yes
'''
        down += f'{resolvectl} revert ppp-sim 2>/dev/null || true\n'
    elif resolver == 'resolvconf':
        up += f'''{{
    [ -n "$DNS1" ] && printf 'nameserver %s\\n' "$DNS1"
    [ -n "$DNS2" ] && printf 'nameserver %s\\n' "$DNS2"
}} | {resolvconf} -a ppp-sim
'''
        down += f'{resolvconf} -d ppp-sim 2>/dev/null || true\n'
    unit = f'''[Unit]
Description=A7680C PPP UART Internet (controlled by Pi IoT)
After=network.target

[Service]
Type=simple
ExecStart={pppd} call pi-sim
ExecStopPost=/usr/local/libexec/pi-sim-ip-down ppp-sim
Restart=always
RestartSec=10
# SIGTERM cho pppd trước, cho phép chạy disconnect/ip-down; cuối hạn dọn cả nhóm.
KillMode=mixed
TimeoutStopSec=20

# Không có [Install]: không enable riêng; Python chọn khi nào bật/tắt.
'''
    sudoers = f'''# Chỉ được điều khiển service PPP này; không cấp quyền sudo chung.
{user} ALL=(root) NOPASSWD: /usr/bin/systemctl start pi-sim-ppp.service, /usr/bin/systemctl stop pi-sim-ppp.service
'''
    return {
        '/etc/chatscripts/pi-sim-connect': (connect, 0o600),
        '/etc/chatscripts/pi-sim-disconnect': (disconnect, 0o600),
        '/etc/ppp/peers/pi-sim': (peer, 0o600),
        '/usr/local/libexec/pi-sim-ip-up': (up, 0o755),
        '/usr/local/libexec/pi-sim-ip-down': (down, 0o755),
        '/etc/systemd/system/pi-sim-ppp.service': (unit, 0o644),
        '/etc/sudoers.d/pi-sim-ppp': (sudoers, 0o440),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apn', required=True)
    parser.add_argument('--user', default='pi')
    parser.add_argument('--baud', type=int, default=115200,
                        help='Phải đúng baud hiện tại của UART modem; mặc định 115200')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Chạy bằng sudo python3 ...')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,99}', args.apn):
        parser.error('Điền APN thật của nhà mạng, chỉ dùng chữ/số/dấu chấm/gạch ngang.')
    if not re.fullmatch(r'[a-z_][a-z0-9_-]*', args.user):
        parser.error('Tên user Linux không hợp lệ.')
    pwd.getpwnam(args.user)
    if args.baud not in (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600):
        parser.error('Baud không được hỗ trợ bởi bộ cấu hình này.')
    programs = {name: shutil.which(name) for name in
                ('pppd', 'chat', 'ip', 'visudo', 'resolvectl', 'resolvconf')}
    if any(not programs[n] for n in ('pppd', 'chat', 'ip', 'visudo')):
        parser.error('Thiếu ppp/chat/ip/sudo; cài: sudo apt install ppp iproute2 sudo')
    if not Path('/dev/serial0').exists():
        parser.error('Chưa có /dev/serial0. Bật UART và tắt serial console bằng raspi-config.')
    if not Path('/usr/bin/systemctl').exists() or not Path('/usr/bin/sudo').exists():
        parser.error('Cần systemd và sudo ở /usr/bin trên Raspberry Pi OS/Debian.')
    status = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', SERVICE])
    if status.returncode == 0:
        parser.error('Dừng chương trình IoT và sudo systemctl stop pi-sim-ppp.service trước.')
    # Không tự thay cấu hình DNS của hệ điều hành.
    resolved_active = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet',
                                      'systemd-resolved.service']).returncode == 0
    resolv_path = str(Path('/etc/resolv.conf').resolve())
    if (programs['resolvectl'] and resolved_active
            and resolv_path in ('/run/systemd/resolve/stub-resolv.conf',
                                '/run/systemd/resolve/resolv.conf')):
        resolver = 'resolved'
    elif programs['resolvconf'] and resolv_path == '/run/resolvconf/resolv.conf':
        resolver = 'resolvconf'
    else:
        parser.error('DNS chưa được resolved/resolvconf quản lý. Xem bước DNS trong hướng dẫn; '
                     'chưa ghi cấu hình PPP nào.')

    files = make_files(args.apn, args.baud, args.user, resolver,
                       programs['pppd'], programs['chat'], programs['ip'],
                       programs['resolvectl'], programs['resolvconf'])
    # Kiểm tra cú pháp trước mọi thay đổi.
    with tempfile.TemporaryDirectory(prefix='pi-sim-validate-') as temporary:
        checkfile = Path(temporary) / 'sudoers'
        checkfile.write_text(files['/etc/sudoers.d/pi-sim-ppp'][0])
        run([programs['visudo'], '-cf', str(checkfile)])
        for name in ('up', 'down'):
            run(['/bin/sh', '-n'], input=files['/usr/local/libexec/pi-sim-ip-' + name][0])
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    for name, (text, mode) in files.items():
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise RuntimeError(f'Từ chối ghi lên symlink: {path}')
        if path.exists():
            backup = path.with_name(path.name + '.bak-' + stamp)
            shutil.copy2(path, backup)
            print('Sao lưu:', backup)
        fd, temporary = tempfile.mkstemp(prefix='.pi-sim-', dir=path.parent)
        try:
            with os.fdopen(fd, 'w') as output:
                output.write(text)
            os.chmod(temporary, mode)
            os.chown(temporary, 0, 0)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        print('Đã ghi:', path)
    run(['/usr/bin/systemctl', 'daemon-reload'])
    print('Xong. DNS:', resolver, '| UART: /dev/serial0 | baud:', args.baud)
    print('PPP chưa được chạy. Tiếp theo đặt SIMULATION_MODE=True, chạy python -m src.main --keyboard rồi nhập w.')
    print('Cần đổi APN/baud: dừng IoT, dừng PPP, rồi chạy lại bộ cấu hình.')


if __name__ == '__main__':
    main()
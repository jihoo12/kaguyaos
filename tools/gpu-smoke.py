#!/usr/bin/env python3
"""Boot a disposable QEMU snapshot, save serial output and QMP screenshots.
Run inside nix develop after building the kernel and preparing nvme.img.
"""
import argparse
from contextlib import ExitStack
import http.server
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time

import guest_selfhost

parser = argparse.ArgumentParser()
parser.add_argument('--shutdown', action='store_true', help='Type shutdown and require guest-initiated QEMU power off')
parser.add_argument('--cpus', type=int, default=2, choices=range(1, 65), help='Number of emulated CPUs')
parser.add_argument('--kvm', action='store_true', help='Use KVM with the host CPU for this guest')
parser.add_argument('--require-smp', action='store_true', help='Require all CPUs online and AP context switches before shutdown')
parser.add_argument('--abi', action='store_true', help='Run verify.kef compatibility, shared-thread and timer-preemption checks')
parser.add_argument('--command', action='append', default=[], help='Run a shell command in the snapshot and print its serial output (repeatable)')
parser.add_argument('--editor', action='store_true', help='Edit a note, save, discard a change and read back after a guest reset')
parser.add_argument('--jihoo', action='store_true', help='Edit, build and run a Jihoo program with the guest compiler')
parser.add_argument('--selfhost', action='store_true', help='Rebuild Jihoo twice on a disk prepared with KAGUYA_JIHOO=selfhost')
parser.add_argument('--system', action='store_true', help='Edit, rebuild and boot the guest kernel on a KAGUYA_JIHOO=system snapshot')
parser.add_argument('--busybox', action='store_true', help='Exercise a static busybox ELF and mixed KEF/ELF pipelines')
parser.add_argument('--linux', action='store_true', help='Run the Jihoo Linux ELF probe installed by tools/prepare-linux-test.sh')
parser.add_argument('--keyboard-stress', action='store_true', help='Exercise Shift, Backspace and more than one USB ring wrap')
parser.add_argument('--usb-mouse', action='store_true', help='Add a mouse before the keyboard to test HID filtering')
parser.add_argument('--no-keyboard', action='store_true', help='Hardware-shell boot with an empty xHCI controller')
parser.add_argument('--resolution', help='Preferred GOP resolution, e.g. 2560x1440 (GOP only)')
parser.add_argument('--hardware-shell', action='store_true', help='Test diskless ring-3 shell with a USB keyboard')
parser.add_argument('--jihoo-shell', action='store_true', help='Test the standalone Jihoo diskless USB shell')
parser.add_argument('--jihoo-nvme', action='store_true', help='Test the standalone Jihoo shell on an existing disposable NVMe image')
parser.add_argument('--shell-io', action='store_true', help='Check diskless shell pipes, redirection and exec arguments')
parser.add_argument('--network', action='store_true', help='Check ping and wget against a local HTTP fixture')
parser.add_argument('--jogak', action='store_true', help='Check the active providers reported by the guest shell')
parser.add_argument('--disk-image', type=Path, help='Use a prepared NVMe image instead of nvme.img')
parser.add_argument('--kernel-image', type=Path, help='Use an alternate EFI artifact for this boot mode')
parser.add_argument('--hardware-test', action='store_true', help='Test the isolated diagnostic EFI without NVMe, USB or network devices')
parser.add_argument('--cpu-test', action='store_true', help='Test the standalone jihoo CPU/page-table EFI without disks or external devices')
parser.add_argument('--ring3-test', action='store_true', help='Test standalone jihoo KEF execution and syscall round trips without disks')
parser.add_argument('--filesystem-test', action='store_true', help='Test standalone jihoo RAM filesystem and ring-3 checks without disks')
parser.add_argument('--scheduler-test', action='store_true', help='Test standalone jihoo scheduling and blocking pipe syscalls without devices')
parser.add_argument('--backend', choices=['virtio', 'gop'], help='Override the display hardware in QEMU')
parser.add_argument('--output', type=Path, default=Path('/tmp/kaguya-gpu-smoke'))
args = parser.parse_args()
if args.jihoo_shell or args.jihoo_nvme:
    if args.jihoo_shell and args.jihoo_nvme:
        parser.error('choose jihoo-shell or jihoo-nvme')
    if args.hardware_shell or args.hardware_test or args.cpu_test or args.ring3_test or args.filesystem_test or args.scheduler_test:
        parser.error('choose jihoo-shell or another boot mode')
    args.hardware_shell = True
if args.scheduler_test:
    if args.filesystem_test or args.ring3_test or args.cpu_test or args.hardware_test or args.hardware_shell:
        parser.error('choose scheduler-test or another boot mode')
    args.filesystem_test = True
if args.filesystem_test:
    if args.ring3_test or args.cpu_test or args.hardware_test or args.hardware_shell:
        parser.error('choose filesystem-test, ring3-test, cpu-test, hardware-test or hardware-shell')
    args.ring3_test = True
if args.ring3_test:
    if args.cpu_test or args.hardware_test or args.hardware_shell:
        parser.error('choose ring3-test, cpu-test, hardware-test or hardware-shell')
    args.cpu_test = True
if args.cpu_test:
    if args.hardware_test or args.hardware_shell:
        parser.error('choose cpu-test, hardware-test or hardware-shell')
    args.hardware_test = True
if args.hardware_test and args.hardware_shell:
    parser.error('choose hardware-test or hardware-shell')
if args.shutdown and (args.hardware_test or args.no_keyboard):
    parser.error('--shutdown requires a shell with a keyboard')
if args.no_keyboard and (not args.hardware_shell or args.keyboard_stress):
    parser.error('--no-keyboard requires hardware-shell and cannot be combined with stress')
if args.shell_io and (not args.hardware_shell or args.no_keyboard):
    parser.error('--shell-io requires hardware-shell with a keyboard')
isolated = args.hardware_test or (args.hardware_shell and not args.jihoo_nvme)
if args.require_smp and (args.cpus < 2 or not args.shutdown or isolated):
    parser.error('--require-smp requires a normal kernel, at least two CPUs and --shutdown')
if args.abi and (args.hardware_test or args.no_keyboard):
    parser.error('--abi requires a shell with a keyboard and verify.kef')
if args.command and (args.hardware_test or args.no_keyboard):
    parser.error('--command requires a shell with a keyboard')
if (args.editor or args.jihoo or args.selfhost or args.busybox or args.linux) and isolated:
    parser.error('--editor, --jihoo, --selfhost, --busybox and --linux require a normal NVMe shell')
if args.network and isolated:
    parser.error('--network requires the normal kernel')
if args.jogak and (args.hardware_test or args.no_keyboard):
    parser.error('--jogak requires a shell and keyboard')
if args.disk_image and isolated:
    parser.error('--disk-image requires the normal kernel')
if args.system and (args.hardware_test or args.hardware_shell or args.selfhost or args.jihoo or args.editor):
    parser.error('--system requires its own NVMe boot and reboot test')
root = Path(__file__).resolve().parent.parent
development = 'system' if args.system else 'selfhost' if args.selfhost else None
disk = args.disk_image or root / (f'target/{development}/nvme.img' if development else 'nvme.img')
if development and not disk.is_file():
    parser.error(f'Missing {disk}. Prepare the image with KAGUYA_JIHOO={development} ./user/insert.sh')
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
with ExitStack() as resources, tempfile.TemporaryDirectory(prefix='kaguya-qmp-') as tmp:
    tmp = Path(tmp)
    requests = []
    if args.network:
        class Fixture(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                route = self.path.split('?', 1)[0]
                payload = b'jihoo-http-body\n'
                status = 200
                if route == '/redirect/start':
                    status = 302
                    payload = b''
                elif route == '/missing':
                    status = 404
                    payload = b'not found\n'
                elif route == '/short':
                    payload = b'xy'
                elif route == '/large':
                    payload = b'jihoo-large-body\n' * 600
                self.send_response(status)
                self.send_header('Content-Length', str(10 if route == '/short' else len(payload)))
                self.send_header('Connection', 'close')
                if status == 302:
                    self.send_header('Location', '../ok?from=redirect')
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *unused):
                pass

        http_server = resources.enter_context(http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fixture))
        http_thread = threading.Thread(target=http_server.serve_forever, daemon=True)
        http_thread.start()
        resources.callback(http_thread.join, 2)
        resources.callback(http_server.shutdown)
    boot = tmp / 'esp/EFI/BOOT'
    boot.mkdir(parents=True)
    kernel = 'target/hardware-test/esp/EFI/BOOT/BOOTX64.EFI' if args.hardware_test else 'target/kaguya/os.efi'
    if args.cpu_test:
        kernel = 'target/jihoo-kernel/cpu-test/os.efi'
    if args.ring3_test:
        kernel = 'target/jihoo-kernel/ring3-test/os.efi'
    if args.filesystem_test:
        kernel = 'target/jihoo-kernel/filesystem-test/os.efi'
    if args.scheduler_test:
        kernel = 'target/jihoo-kernel/scheduler-test/os.efi'
    if args.hardware_shell:
        kernel = 'target/hardware-shell/esp/EFI/BOOT/BOOTX64.EFI'
    if args.jihoo_shell:
        kernel = 'target/jihoo-kernel/shell/os.efi'
    if args.jihoo_nvme:
        kernel = 'target/jihoo-kernel/nvme-shell/os.efi'
    image = args.kernel_image.resolve() if args.kernel_image else root / kernel
    if args.system:
        menu = root / 'target/system-menu/BOOTX64.EFI'
        if not menu.is_file():
            parser.error('Build the firmware menu with bash tools/build-system-menu.sh')
        (boot.parent / 'KAGUYA').mkdir()
        shutil.copyfile(image, boot.parent / 'KAGUYA/SEED.EFI')
        shutil.copyfile(menu, boot / 'BOOTX64.EFI')
    else:
        shutil.copyfile(image, boot / 'BOOTX64.EFI')
    qmp = tmp / 'qmp.sock'
    # Read the plan that travelled with this image, never pending preferences.
    net, display = 'e1000', 'virtio-gpu'
    profile = image.with_name('jogak.profile')
    if isolated:
        net, display = 'none', 'gop'
        args.backend = 'gop'
    elif profile.is_file():
        match = re.fullmatch(r'net=(none|e1000)\ndisplay=(gop|virtio-gpu)\n', profile.read_text())
        if not match:
            parser.error(f'invalid boot profile in {profile}')
        net, display = match.groups()
    if args.network and net == 'none':
        parser.error('--network requires an image built with an Ethernet provider')
    if args.backend is None:
        args.backend = 'virtio' if display == 'virtio-gpu' else 'gop'
    active_display = display if args.backend == 'virtio' else 'gop'
    gpu = ['-vga', 'none', '-device', 'virtio-vga'] if args.backend == 'virtio' else ['-vga', 'std']
    if args.resolution:
        if args.backend != 'gop' or not re.fullmatch(r'[1-9][0-9]{2,4}x[1-9][0-9]{2,4}', args.resolution):
            parser.error('--resolution requires GOP and WIDTHxHEIGHT')
        width, height = map(int, args.resolution.split('x'))
        gpu = ['-vga', 'none', '-device', f'VGA,xres={width},yres={height},vgamem_mb=64']
    memory = os.environ.get('KAGUYA_MEMORY', '1024' if development else '256')
    command = ['qemu-system-x86_64', '-smp', str(args.cpus), '-m', memory, '-bios', os.environ['OVMF_BIOS'],
               '-drive', f'format=raw,file=fat:ro:{tmp / "esp"}',
               '-snapshot', '-display', 'none', '-serial', f'file:{out / "serial.log"}',
               '-qmp', f'unix:{qmp},server=on,wait=off', *gpu]
    if not (args.editor or args.jihoo or development):
        command.append('-no-reboot')
    if args.kvm:
        command += ['-accel', 'kvm', '-cpu', 'host']
    elif not isolated:
        command += ['-cpu', os.environ.get('KAGUYA_CPU', 'qemu64,+rdrand')]
    if not isolated:
        command += [
               '-drive', f'file={str(disk.resolve()).replace(",", ",,")},if=none,id=nvm,format=raw',
               '-device', 'nvme,serial=deadbeef,drive=nvm',
               '-device', 'qemu-xhci,id=xhci,msi=off,msix=off', '-device', 'usb-kbd,bus=xhci.0',
        ]
        if net == 'none':
            command += ['-nic', 'none']
        else:
            command += ['-device', 'e1000,netdev=net0', '-netdev', 'user,id=net0']
    else:
        command += ['-nic', 'none']
        if args.hardware_shell:
            command += ['-device', 'qemu-xhci,id=xhci,msi=off,msix=off']
            if args.usb_mouse:
                command += ['-device', 'usb-mouse,bus=xhci.0']
            if not args.no_keyboard:
                command += ['-device', 'usb-kbd,bus=xhci.0']
                command += ['-device', 'usb-mouse,bus=xhci.0']
    with (out / 'qemu.log').open('w') as log:
        process = subprocess.Popen(command, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 60
            while not qmp.exists():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('QEMU did not start; see qemu.log')
                time.sleep(.1)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(10)
                sock.connect(str(qmp))
                stream = sock.makefile('rwb', buffering=0)
                json.loads(stream.readline())
                def execute(name, arguments=None):
                    stream.write((json.dumps({'execute': name, 'arguments': arguments or {}}) + '\n').encode())
                    while True:
                        response = json.loads(stream.readline())
                        if 'error' in response:
                            raise RuntimeError(response['error'])
                        if 'return' in response:
                            return response['return']
                def send_key(key):
                    execute('human-monitor-command', {'command-line': f'sendkey {key}'})
                    time.sleep(.1)
                def send_text(command):
                    keys = {' ': 'spc', '.': 'dot', '|': 'shift-backslash',
                            '>': 'shift-dot', '<': 'shift-comma', '/': 'slash',
                            ':': 'shift-semicolon', '-': 'minus', '?': 'shift-slash',
                            '=': 'equal', '#': 'shift-3', ',': 'comma', '\'': 'apostrophe',
                            '"': 'shift-apostrophe', '\\': 'backslash', '%': 'shift-5',
                            '_': 'shift-minus', '+': 'shift-equal', ';': 'semicolon',
                            '(': 'shift-9', ')': 'shift-0', '!': 'shift-1', '*': 'shift-8',
                            '$': 'shift-4', '&': 'shift-7', '@': 'shift-2', '^': 'shift-6',
                            '[': 'bracket_left', ']': 'bracket_right', '~': 'shift-grave_accent',
                            '{': 'shift-bracket_left', '}': 'shift-bracket_right', '`': 'grave_accent'}
                    for char in command:
                        key = f'shift-{char.lower()}' if 'A' <= char <= 'Z' else keys.get(char, char)
                        send_key(key)
                def serial_text():
                    return (out / 'serial.log').read_text(errors='replace')
                def wait_output(start, description, timeout=15, marker=None):
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        added = serial_text()[start:]
                        if (marker is not None and marker in added) or (marker is None and added.rstrip().endswith('kaguya>')):
                            return added
                        if process.poll() is not None:
                            break
                        time.sleep(.1)
                    raise RuntimeError(f'Guest did not complete {description}. See serial.log')
                def shell_command(command, timeout=15):
                    start = len(serial_text())
                    send_text(command)
                    send_key('ret')
                    return wait_output(start, command, timeout)
                def open_editor(path):
                    start = len(serial_text())
                    send_text(f'edit {path}')
                    send_key('ret')
                    wait_output(start, 'editor startup', marker='edit: Ctrl-S save, Ctrl-Q quit')
                def save_editor(screenshot):
                    send_key('ctrl-s')
                    time.sleep(.5)
                    execute('screendump', {'filename': str(out / screenshot)})
                    start = len(serial_text())
                    send_key('ctrl-q')
                    wait_output(start, 'editor save and quit')
                def reboot():
                    # The QEMU snapshot survives a reset. The base image is never written.
                    start = len(serial_text())
                    execute('system_reset')
                    wait_output(start, 'NVMe reboot', timeout=60)
                execute('qmp_capabilities')
                menu_prompt = 'Choose 1 or 2. Press Esc to return to firmware.'
                if args.system:
                    wait_output(0, 'system menu', timeout=60, marker=menu_prompt)
                    send_key('1')
                    wait_output(0, 'seed selection', marker=r'Loading \EFI\KAGUYA\SEED.EFI')
                while True:
                    serial = (out / 'serial.log').read_text(errors='replace') if (out / 'serial.log').exists() else ''
                    marker = 'FILESYSTEM TEST READY' if args.filesystem_test else ('RING3 TEST READY' if args.ring3_test else ('CPU TEST READY' if args.cpu_test else ('HARDWARE TEST READY' if args.hardware_test else 'kaguya>')))
                    if args.scheduler_test:
                        marker = 'SCHEDULER TEST READY'
                    if marker in serial:
                        break
                    if time.monotonic() > deadline or process.poll() is not None:
                        raise RuntimeError('Shell did not start; see serial.log')
                    time.sleep(.2)
                if active_display == 'virtio-gpu' and 'virtio-gpu: scanout' not in serial:
                    raise RuntimeError('Shell booted without virtio-gpu')
                time.sleep(1)
                execute('screendump', {'filename': str(out / 'desktop.ppm')})
                if args.resolution:
                    with (out / 'desktop.ppm').open('rb') as capture:
                        capture.readline()
                        actual = tuple(map(int, capture.readline().split()))
                    if actual != (width, height):
                        raise RuntimeError(f'Firmware selected {actual}, wanted {(width, height)}')
                if not args.hardware_test and not args.no_keyboard:
                    # Exercise USB keyboard -> userspace shell -> display update.
                    for key in ['c', 'l', 'e', 'a', 'r', 'ret', 'h', 'e', 'l', 'p', 'ret']:
                        execute('human-monitor-command', {'command-line': f'sendkey {key}'})
                        time.sleep(.15)
                    deadline = time.monotonic() + 30
                    while True:
                        final = (out / 'serial.log').read_text(errors='replace')
                        output = final[len(serial):]
                        if 'shutdown' in output and output.rstrip().endswith('kaguya>'):
                            break
                        if time.monotonic() > deadline:
                            raise RuntimeError('Shell help timed out')
                        time.sleep(.2)
                    time.sleep(.5)
                    execute('screendump', {'filename': str(out / 'help.ppm')})
                    if 'help' not in final[len(serial):] or 'shutdown' not in final[len(serial):]:
                        raise RuntimeError('Shell help command did not complete')
                    if 'screen updates stopped' in final or 'panicked' in final:
                        raise RuntimeError('Kernel/GPU failure; see serial.log')
                    if (out / 'desktop.ppm').read_bytes() == (out / 'help.ppm').read_bytes():
                        raise RuntimeError('Screen did not change after keyboard input')
                    if args.jogak:
                        result = shell_command('jogak status').splitlines()
                        if f'net={net}' not in result or f'display={active_display}' not in result:
                            raise RuntimeError(f'Unexpected Jogak guest status: {result}')
                        if display == 'gop' and 'virtio-gpu:' in serial:
                            raise RuntimeError('GOP-only kernel probed a VirtIO GPU')
                        if net == 'none' and 'e1000:' in serial:
                            raise RuntimeError('Offline kernel probed a NIC')
                        execute('screendump', {'filename': str(out / 'jogak.ppm')})
                        print(f'Jogak: guest reports net={net} display={active_display}')
                elif args.hardware_test:
                    forbidden = ['PCI: Checking', 'NVMe: Init', 'xHCI:', 'Starting scheduler', 'Formatting...']
                    if any(marker in serial for marker in forbidden):
                        raise RuntimeError('Hardware-test unexpectedly initialized a subsystem')
                    if args.cpu_test:
                        required = ['CPU tables: GDT, TSS, per-CPU double-fault stacks and IDT loaded',
                                    'Paging replacement: CR3, kernel permissions, frame reuse and zeroing passed',
                                    'CPU interrupts: breakpoint return and ten PIT ticks passed']
                        if any(marker not in serial for marker in required):
                            raise RuntimeError('Standalone CPU/page-table self-check missing; see serial.log')
                    if args.ring3_test:
                        required = ['Ring3: jihoo KEF, syscall return, user-pointer rejection, NX heap and twenty cleanups passed',
                                    'Ring3: user page fault contained and process frames reclaimed',
                                    'Ring3: NX execution rejected and user-mode timer return passed']
                        if any(marker not in serial for marker in required):
                            raise RuntimeError('Standalone ring-3 self-check missing; see serial.log')
                    if args.filesystem_test:
                        required = ['RAM filesystem: new temporary 8 MiB volume initialized; no disk devices accessed',
                                    'RAM filesystem: create/list/read/sparse write/delete/stale handle and cleanup passed']
                        if any(marker not in serial for marker in required):
                            raise RuntimeError('Standalone RAM filesystem check missing; see serial.log')
                    name = 'filesystem-test.png' if args.filesystem_test else ('ring3-test.png' if args.ring3_test else ('cpu-test.png' if args.cpu_test else 'hardware-test.png'))
                    if args.scheduler_test:
                        required = ['Scheduler: twenty ring3 executions, syscall return and frame reclamation passed',
                                    'Scheduler: spawn, wait, sleep, files, blocking pipe and EOF passed',
                                    'Scheduler: concurrent timer preemption and fault/NX isolation passed']
                        if any(marker not in serial for marker in required):
                            raise RuntimeError('Standalone scheduler check missing; see serial.log')
                        name = 'scheduler-test.png'
                    execute('screendump', {'filename': str(out / name), 'format': 'png'})
                    if args.hardware_shell and 'kaguya>' not in serial:
                        raise RuntimeError('Missing userspace prompt')
                if args.hardware_shell and not args.no_keyboard:
                    listing = shell_command('ls')
                    if 'session' in listing:
                        raise RuntimeError('Previous session file survived reboot')
                    if 'welcome.txt' not in listing:
                        raise RuntimeError('RAM filesystem seed missing')
                    if 'Changes disappear on reboot.' not in shell_command('cat welcome.txt'):
                        raise RuntimeError('RAM filesystem seed read failed')
                    if 'Wrote 5 bytes' not in shell_command('write note hello'):
                        raise RuntimeError('RAM filesystem write failed')
                    if 'hello' not in shell_command('cat note').split('\n', 1)[-1]:
                        raise RuntimeError('RAM filesystem readback failed')
                    if 'Wrote 3 bytes' not in shell_command('write note bye'):
                        raise RuntimeError('RAM filesystem overwrite failed')
                    if 'bye' not in shell_command('cat note').split('\n', 1)[-1]:
                        raise RuntimeError('RAM filesystem overwrite readback failed')
                    if 'Deleted note' not in shell_command('rm note') or 'note' in shell_command('ls'):
                        raise RuntimeError('RAM filesystem deletion failed')
                    if 'Wrote 4 bytes' not in shell_command('write session temp'):
                        raise RuntimeError('Temporary session file creation failed')
                    print('RAM filesystem: seed, list, write, read, overwrite and delete passed')
                    if args.shell_io:
                        seed = 'Changes disappear on reboot.'
                        if seed not in shell_command('cat welcome.txt | cat'):
                            raise RuntimeError('Shell pipeline failed')
                        shell_command('cat welcome.txt > copied')
                        if seed not in shell_command('cat < copied'):
                            raise RuntimeError('Shell input/output redirection failed')
                        shell_command('cat welcome.txt >> copied')
                        if shell_command('cat copied').count(seed) != 2:
                            raise RuntimeError('Shell append redirection failed')
                        if 'welcome.txt' not in shell_command('ls | cat').split('\n', 1)[-1]:
                            raise RuntimeError('Shell listing pipeline failed')
                        if seed not in shell_command('exec cat.kef welcome.txt'):
                            raise RuntimeError('Shell exec arguments failed')
                        if 'missing file name after redirection' not in shell_command('cat >'):
                            raise RuntimeError('Shell missing-redirection error failed')
                        if 'missing command' not in shell_command('ls |'):
                            raise RuntimeError('Shell empty-stage error failed')
                        if 'cannot be piped or redirected' not in shell_command('help > copied'):
                            raise RuntimeError('Shell builtin redirection error failed')
                        if seed not in shell_command('cat welcome.txt' + ' | cat' * 7):
                            raise RuntimeError('Shell maximum-length pipeline failed')
                        shell_command('rm copied')
                        print('Shell I/O: pipelines, redirection, append, exec and syntax errors passed')
                    # Each program gets its own page tables; exiting must return every frame.
                    loads = [re.search(r'\[kef\] loaded .*, (\d+) frames in use', shell_command('ls'))
                             for _ in range(40)]
                    if None in loads:
                        raise RuntimeError('Program frame usage missing from exec output')
                    if len({load.group(1) for load in loads}) != 1:
                        raise RuntimeError(f'Exited program frames were not reclaimed: {[l.group(1) for l in loads]}')
                    print('Exec memory: 40 sequential programs used a constant number of frames')
                if args.editor:
                    shell_command('rm qa-note')
                    open_editor('qa-note')
                    send_text('kaguya')
                    send_key('ret')
                    send_text('nots')
                    send_key('left')
                    send_key('e')
                    save_editor('editor.ppm')
                    if 'kaguya\nnotes' not in shell_command('cat qa-note'):
                        raise RuntimeError('Editor saved unexpected text')
                    open_editor('qa-note')
                    send_text('discard')
                    start = len(serial_text())
                    send_key('ctrl-q')
                    time.sleep(.3)
                    if 'kaguya>' in serial_text()[start:]:
                        raise RuntimeError('The editor quit without confirming a dirty buffer')
                    send_key('ctrl-q')
                    if 'unsaved changes discarded' not in wait_output(start, 'editor discard'):
                        raise RuntimeError('No discard confirmation')
                    reboot()
                    saved = shell_command('cat qa-note')
                    if 'kaguya\nnotes' not in saved or 'discard' in saved:
                        raise RuntimeError('Saved note did not survive a guest reset')
                    print('Editor saved multiline text, discarded a change and reopened the note after reset')
                if args.jihoo:
                    def compile_command(command, output=None, programs=1):
                        result = shell_command(command, timeout=120)
                        if result.count('[elf] exit 0') != programs or (output and f'\n{output}\n' not in result):
                            raise RuntimeError(f'Guest compiler check failed\n{result}')

                    if 'mkdir:' in shell_command('mkdir qa-src'):
                        raise RuntimeError('Expected an unused qa-src directory name')
                    shell_command('cd qa-src')
                    if '\n/qa-src\n' not in shell_command('pwd'):
                        raise RuntimeError('Could not enter the source directory')
                    open_editor('test.jh')
                    send_text('fn main() {')
                    send_key('ret')
                    send_text('    println("Built inside kaguyaOS")')
                    send_key('ret')
                    send_text('}')
                    save_editor('source.ppm')
                    if 'refusing to overwrite' not in shell_command('cat test.jh > /qa-src/test.jh'):
                        raise RuntimeError('Absolute path bypassed input protection')
                    compile_command('run test.jh', 'Built inside kaguyaOS', 2)
                    compile_command('run /lib/hello.jh "two words"', 'Hello, two words!', 2)
                    native = shell_command('run --kef /lib/native.jh "two words"', timeout=120)
                    if ('[elf] exit 0' not in native or native.count('[kef] loaded ') != 1 or
                            '\nHello from KEF, two words!\nTask terminated with exit code 0' not in native):
                        raise RuntimeError(f'Native KEF greeting failed\n{native}')
                    wrong_entry = shell_command('run --kef test.jh', timeout=120)
                    if ('kaguya_main' not in wrong_entry or '[elf] exit 1' not in wrong_entry or
                            '[kef] loaded ' in wrong_entry):
                        raise RuntimeError(f'Expected a native entry point diagnostic\n{wrong_entry}')
                    build = 'jihoo build --freestanding test.jh -o test'
                    compile_command(build)
                    compile_command('./test | cat', 'Built inside kaguyaOS')
                    shell_command("""write test.jh 'fn main() { println("revised") }'""")
                    compile_command(build)
                    compile_command('./test', 'revised')
                    execute('screendump', {'filename': str(out / 'jihoo.ppm')})
                    shell_command('write bad.jh broken')
                    failure = shell_command('run bad.jh', timeout=120)
                    if failure.count('[elf] loaded') != 1 or '[elf] exit 1' not in failure:
                        raise RuntimeError(f'Failed build ran a program or lost its status\n{failure}')
                    listing = shell_command('ls -1')
                    if '\ntest.jh\n' not in listing or re.search(r'(?m)^\.run\d{3}/$', listing):
                        raise RuntimeError('The run command left temporary files behind')
                    shell_command('cd ..')
                    if 'directory not empty' not in shell_command('rmdir qa-src'):
                        raise RuntimeError('Removed a non-empty directory')
                    reboot()
                    compile_command('qa-src/test', 'revised')
                    if 'println("revised")' not in shell_command('cat qa-src/test.jh'):
                        raise RuntimeError('Source change did not persist across reset')
                    print('Jihoo guest editor, argv, KEF, rebuild, failed build cleanup and persistent ELF passed')
                if args.system:
                    banner = 'Kernel built inside kaguyaOS'
                    if banner in serial:
                        raise RuntimeError('Unexpected test banner in the seed kernel')
                    source = 'standalone/platform.jh'
                    lines = (root / 'src/jihoo' / source).read_text().splitlines()
                    line = next(i for i, text in enumerate(lines, 1) if 'jihoo kernel runtime:' in text)
                    open_editor('/src/' + source)
                    send_key('ctrl-g')
                    send_text(str(line))
                    send_key('ret')
                    send_text(f'        runtime.output("{banner}\\n")')
                    send_key('ret')
                    save_editor('system-edit.ppm')
                    proof = guest_selfhost.build_system(shell_command)
                    execute('screendump', {'filename': str(out / 'system-build.png'), 'format': 'png'})
                    start = len(serial_text())
                    send_text('reboot')
                    send_key('ret')
                    reset = wait_output(start, 'guest cold reset', timeout=90, marker=menu_prompt)
                    if 'Reboot: requesting UEFI cold reset' not in reset:
                        raise RuntimeError('The seed did not request a cold reset')
                    execute('screendump', {'filename': str(out / 'system-menu.png'), 'format': 'png'})
                    start = len(serial_text())
                    send_key('2')
                    booted = wait_output(start, 'rebuilt kernel', timeout=120)
                    for required in ['Loading /build/os.efi from NVMe', banner, 'Rebuilt shell. Commands use /build first.',
                                     'NVMe filesystem: existing volume mounted; no automatic formatting']:
                        if required not in booted:
                            raise RuntimeError(f'Missing guest boot marker {required!r}\n{booted}')
                    execute('screendump', {'filename': str(out / 'system-boot.png'), 'format': 'png'})
                    guest_selfhost.after_system_boot(shell_command, proof)
                    if args.jogak:
                        providers = shell_command('jogak status').splitlines()
                        if f'net={net}' not in providers or f'display={active_display}' not in providers:
                            raise RuntimeError(f'Unexpected providers after guest rebuild: {providers}')
                    print('Guest-built EFI booted with the edited banner and launched the rebuilt shell', flush=True)
                if args.selfhost:
                    proof = guest_selfhost.build(shell_command)
                    execute('screendump', {'filename': str(out / 'selfhost.png'), 'format': 'png'})
                    reboot()
                    guest_selfhost.after_reboot(shell_command, proof)
                    execute('screendump', {'filename': str(out / 'selfhost-reboot.png'), 'format': 'png'})
                if args.linux:
                    if 'expected a KEF or static Linux ELF' not in shell_command('exec qa-broken'):
                        raise RuntimeError('Malformed ELF accepted')
                    if 'ELF needs a dynamic linker' not in shell_command('exec qa-dynamic'):
                        raise RuntimeError('ELF requiring an interpreter accepted')
                    for command in ['''linux-probe "two words" "" 'a|b' ''',
                                    '''exec linux-probe two\\ words '' "a|b" | cat''']:
                        result = shell_command(command, timeout=30)
                        if 'Linux ABI passed' not in result or '[elf] exit 0' not in result:
                            raise RuntimeError(f'Jihoo Linux ABI check failed\n{result}')
                    if 'from Jihoo on Linux' not in shell_command('cat qa-linux'):
                        raise RuntimeError('KEF could not read the file written through Linux std.fs')
                    for mode in ['spin', 'sleep']:
                        start = len(serial_text())
                        send_text(f'linux-probe {mode}')
                        send_key('ret')
                        wait_output(start, mode, marker=f'Linux {mode} ready')
                        send_key('ctrl-c')
                        if '[elf] exit 130' not in wait_output(start, f'Ctrl-C during {mode}', timeout=8):
                            raise RuntimeError(f'Could not interrupt {mode}')
                        if '\n130\n' not in shell_command('status'):
                            raise RuntimeError('Shell lost the interrupted child status')
                    if args.network:
                        result = shell_command(f'linux-probe http {http_server.server_port}', timeout=30)
                        if '/linux' not in requests or 'Linux TCP client passed' not in result or '[elf] exit 0' not in result:
                            raise RuntimeError(f'Linux socket check failed\n{result}')
                        print('Linux TCP client reached the local HTTP fixture')
                    print('Linux ELF passed argv, envp, VM, descriptors, files, TLS, clock and terminal checks')
                if args.busybox:
                    def busybox(command, *expected):
                        result = shell_command(command, timeout=45)
                        body = result.partition('\n')[2]
                        if '[elf] exit 0' not in body or re.search(r'\[elf\] exit [1-9]', body) or any(s not in body for s in expected):
                            raise RuntimeError(f'BusyBox failed for {command!r}\n{result}')
                        return result
                    before = busybox('uname -m', 'x86_64')
                    busybox(r'''printf '%s|%s\n' "one two" "" | cat''', 'one two|\n')
                    busybox(r"printf 'red\nblue\nred\n' > qa-colors")
                    busybox('cat qa-colors | sort | uniq -c', '1 blue', '2 red')
                    busybox('cp qa-colors qa-copy')
                    busybox('grep blue < qa-copy', 'blue\n')
                    if 'refusing to overwrite' not in shell_command('cat qa-copy | cat > qa-copy'):
                        raise RuntimeError('Shell did not protect the input from truncation')
                    if '\n2\n' not in shell_command('status'):
                        raise RuntimeError('Shell lost the command error status')
                    busybox('wc -c < qa-copy', '\n13\n')
                    busybox(r"printf 'a\0b' > qa-data")
                    busybox('cat qa-data | wc -c', '\n3\n')
                    busybox("printf '' > qa-empty")
                    busybox('cat qa-empty | wc -c', '\n0\n')
                    busybox('seq 1 10000 | wc -l', '\n10000\n')
                    busybox('ls -1 | grep busybox', 'busybox\n')
                    busybox('seq 1 256', '\n256\n')
                    def screen(name):
                        time.sleep(.4)
                        path = out / f'{name}.ppm'
                        execute('screendump', {'filename': str(path)})
                        return path.read_bytes()
                    live = screen('live')
                    send_key('pgup')
                    if screen('scrollback') == live:
                        raise RuntimeError('Page Up did not display earlier output')
                    send_key('pgdn')
                    if screen('restored') != live:
                        raise RuntimeError('Page Down did not restore the prompt and cursor')
                    start = len(serial_text())
                    send_text('wc -l')
                    send_key('ret')
                    wait_output(start, 'wc startup', marker='[elf] loaded')
                    send_text('one')
                    send_key('ret')
                    send_text('twx')
                    send_key('backspace')
                    send_text('o')
                    send_key('ret')
                    send_key('ctrl-d')
                    result = wait_output(start, 'wc EOF')
                    if '\n2\n' not in result or '[elf] exit 0' not in result:
                        raise RuntimeError(f'BusyBox console read failed\n{result}')
                    start = len(serial_text())
                    send_text('busybox cat')
                    send_key('ret')
                    wait_output(start, 'cat startup', marker='[elf] loaded')
                    send_key('ctrl-c')
                    if '[elf] exit 130' not in wait_output(start, 'Ctrl-C during read'):
                        raise RuntimeError('Could not interrupt a console read')
                    if '\n130\n' not in shell_command('status'):
                        raise RuntimeError('Shell lost the interrupted child status')
                    after = busybox('uname -m', 'x86_64')
                    def frame_usage(result):
                        return re.search(r'\[elf\] loaded .*, (\d+) frames in use', result).group(1)
                    if frame_usage(before) != frame_usage(after):
                        raise RuntimeError('ELF task frames were not reclaimed')
                    print('BusyBox passed quoted arguments, file operations, mixed pipelines and frame reclamation')
                for command in args.command:
                    print(shell_command(command, timeout=45), flush=True)
                if args.command:
                    execute('screendump', {'filename': str(out / 'commands.ppm')})
                if args.abi:
                    if args.system:
                        shell_command('cd /build')
                    result = shell_command('exec verify.kef compat', timeout=30)
                    if 'Compatibility: legacy files, exec and shared-address-space threads passed' not in result or 'Task terminated with exit code 0' not in result:
                        raise RuntimeError('Syscall compatibility or shared-thread test failed')
                    execute('screendump', {'filename': str(out / 'abi.ppm')})
                    magic, dimensions, maximum, pixels = (out / 'abi.ppm').read_bytes().split(b'\n', 3)
                    image_width, image_height = map(int, dimensions.split())
                    if magic != b'P6' or maximum != b'255' or len(pixels) != image_width * image_height * 3:
                        raise RuntimeError('Unexpected ABI capture format')
                    origins = []
                    for color in [b'\x12\x34\xab', b'\x23\x45\xbc', b'\x34\x56\xcd']:
                        offsets = [i // 3 for i in range(0, len(pixels), 3) if pixels[i:i+3] == color]
                        if not offsets:
                            raise RuntimeError('Terminal region cell was not drawn')
                        origins.append((min(i % image_width for i in offsets), min(i // image_width for i in offsets)))
                    x, y = origins[0]
                    if origins != [(x, y), (x + 8, y), (x, y + 16)]:
                        raise RuntimeError(f'Terminal region length/width ABI mismatch: {origins}')
                    result = shell_command('exec verify.kef preemption', timeout=30)
                    if result.count('Task terminated with exit code 0') != 3:
                        raise RuntimeError('Concurrent user timer preemption failed')
                    if args.system:
                        shell_command('cd /')
                    print('ABI: legacy files, exec, shared threads, terminal region and concurrent timer preemption passed')
                if args.network:
                    ping = shell_command('ping 10.0.2.2', timeout=30)
                    if '10 packets transmitted, 10 received, 0% packet loss' not in ping:
                        raise RuntimeError('Gateway ping failed')
                    base = f'http://10.0.2.2:{http_server.server_port}'
                    if 'jihoo-http-body' not in shell_command(f'wget {base}/ok'):
                        raise RuntimeError('HTTP body read failed')
                    if 'jihoo-http-body' not in shell_command(f'wget {base}/redirect/start'):
                        raise RuntimeError('HTTP redirect failed')
                    if '/ok?from=redirect' not in requests:
                        raise RuntimeError('HTTP relative path/query resolution failed')
                    shell_command(f'wget {base}/ok > fetched')
                    if 'jihoo-http-body' not in shell_command('cat fetched'):
                        raise RuntimeError('HTTP redirected output failed')
                    large = shell_command(f'wget {base}/large', timeout=30)
                    if large.count('jihoo-large-body') != 600:
                        raise RuntimeError('HTTP streaming body read failed')
                    shell_command(f'wget {base}/large | cat | cat > piped', timeout=30)
                    piped = shell_command('cat piped', timeout=30)
                    if piped.count('jihoo-large-body') != 600 or 'jihoo-large-body\n' * 600 not in piped:
                        raise RuntimeError('HTTP body through bounded pipes failed')
                    shell_command('rm piped')
                    if 'exit code 1' not in shell_command(f'wget {base}/missing'):
                        raise RuntimeError('HTTP error status did not fail')
                    if 'body shorter than Content-Length' not in shell_command(f'wget {base}/short'):
                        raise RuntimeError('HTTP incomplete body did not fail')
                    if 'https is not supported' not in shell_command('wget https://example.com'):
                        raise RuntimeError('HTTPS rejection failed')
                    shell_command('rm fetched')
                    final = (out / 'serial.log').read_text(errors='replace')
                    if any(marker in final for marker in ['EXCEPTION OCCURRED', 'panicked', 'panic:']):
                        raise RuntimeError('Userspace or kernel panic during network checks')
                    print('Network: gateway ping, HTTP streaming, bounded pipes, redirects, output and error cases passed')
                if args.keyboard_stress:
                    baseline = (out / 'serial.log').read_text(errors='replace')
                    for key in ['shift-a', 'b', 'backspace', 'ret'] + ['h', 'e', 'l', 'p', 'ret'] * 30:
                        execute('human-monitor-command', {'command-line': f'sendkey {key}'})
                        time.sleep(.15)
                    deadline = time.monotonic() + 30
                    while True:
                        final = (out / 'serial.log').read_text(errors='replace')
                        added = final[len(baseline):]
                        if added.count('Commands:') == 30 and added.rstrip().endswith('kaguya>'):
                            break
                        if time.monotonic() > deadline:
                            raise RuntimeError('Keyboard ring-wrap stress timed out')
                        time.sleep(.2)
                    if 'Unknown: A' not in added:
                        raise RuntimeError('Shift/Backspace input failed')
                if args.hardware_shell:
                    final = (out / 'serial.log').read_text(errors='replace')
                    if args.no_keyboard and '0 boot keyboard(s) ready' not in serial:
                        raise RuntimeError('Expected an empty controller')
                    if not args.no_keyboard and 'xHCI: boot keyboard ready' not in serial:
                        raise RuntimeError('No USB keyboard enumerated')
                    if not args.no_keyboard:
                        stop = 'xHCI: first boot keyboard ready; stopping port enumeration'
                        if stop not in serial or 'xHCI: Addressing slot' in serial.split(stop, 1)[1]:
                            raise RuntimeError('Port enumeration did not stop after the first keyboard')
                        expected_slots = 2 if args.usb_mouse else 1
                        if serial.count('xHCI: Assigned Slot ID:') != expected_slots:
                            raise RuntimeError('Unexpected devices enumerated around the keyboard')
                    forbidden = ['Formatting...', 'EXCEPTION OCCURRED', 'panicked']
                    if not args.jihoo_nvme:
                        forbidden.append('NVMe: Init')
                    if args.jihoo_nvme and 'NVMe filesystem: existing volume mounted; no automatic formatting' not in final:
                        raise RuntimeError('NVMe filesystem was not mounted')
                    if any(marker in final for marker in forbidden):
                        raise RuntimeError('Diskless shell failure or storage initialization')
                    execute('screendump', {'filename': str(out / 'hardware-shell.png'), 'format': 'png'})
                if args.shutdown:
                    for key in ['s', 'h', 'u', 't', 'd', 'o', 'w', 'n']:
                        execute('human-monitor-command', {'command-line': f'sendkey {key}'})
                        time.sleep(.15)
                    execute('human-monitor-command', {'command-line': 'sendkey ret'})
                    shutdown_event = False
                    while True:
                        line = stream.readline()
                        if not line:
                            break
                        event = json.loads(line)
                        if event.get('event') == 'SHUTDOWN':
                            data = event.get('data', {})
                            shutdown_event = data.get('guest') is True and data.get('reason') == 'guest-shutdown'
                    process.wait(timeout=10)
                    final = (out / 'serial.log').read_text(errors='replace')
                    if not shutdown_event or process.returncode != 0 or 'Shutdown: requesting UEFI power off' not in final:
                        raise RuntimeError('Guest did not complete UEFI shutdown; see serial.log')
                    if args.require_smp:
                        if args.system:
                            final = final.rsplit('Loading /build/os.efi from NVMe', 1)[-1]
                        if f'[SMP] online CPUs: {args.cpus}' not in final:
                            raise RuntimeError('Expected CPU count did not come online')
                        switches = re.findall(r'\[SMP\] CPU (\d+) context switches: (\d+)', final)
                        if not any(int(cpu) > 0 and int(count) > 0 for cpu, count in switches):
                            raise RuntimeError('No AP ran scheduled tasks')
                        print(f'SMP: {args.cpus} CPUs online, AP scheduling and shutdown parking passed')
                else:
                    execute('quit')
                process.wait(timeout=10)
                label = 'filesystem-test: RAM filesystem/KEF/syscall checks passed' if args.filesystem_test else ('ring3-test: KEF/syscall checks passed' if args.ring3_test else ('cpu-test: CPU/page-table checks passed' if args.cpu_test else ('hardware-test: diagnostic boot passed' if args.hardware_test else f'{active_display}: boot, GPU/console and shell help passed')))
                if args.scheduler_test:
                    label = 'scheduler-test: ring3 scheduling, files and blocking pipe checks passed'
                if args.hardware_shell:
                    label = 'hardware-shell: no-keyboard boot passed' if args.no_keyboard else 'hardware-shell: USB keyboard, clear and help passed'
                    if args.keyboard_stress:
                        label += '; Shift, Backspace and ring-wrap stress passed'
                if args.jihoo_shell:
                    label = label.replace('hardware-shell:', 'jihoo-shell:')
                if args.jihoo_nvme:
                    label = label.replace('hardware-shell:', 'jihoo-nvme:')
                print(f'{label}; artifacts: {out}')
                if args.shutdown:
                    print('Guest-initiated shutdown passed')
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

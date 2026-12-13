#!/usr/bin/env python3
"""Boot a private USB image twice, then exercise the isolated and fallback modes."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import guest_selfhost
from usb_vm import TOOL, machine, workspace_dir

MENU = 'Choose 1, 2 or 3'
PROMPT = 'kaguya> '
KEYS = {' ': 'spc', '/': 'slash', '.': 'dot', '-': 'minus', '>': 'shift-dot',
        '|': 'shift-backslash', '\n': 'ret'}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Session:
    def __init__(self, process, stream, log):
        self.process, self.stream, self.log = process, stream, log

    def text(self):
        return self.log.read_text(errors='replace')

    def execute(self, name, **arguments):
        data = json.dumps({'execute': name, 'arguments': arguments})
        self.stream.write(data.encode() + b'\n')
        while True:
            reply = json.loads(self.stream.readline())
            if 'error' in reply:
                raise RuntimeError(reply['error'])
            if 'return' in reply:
                return reply['return']

    def screen(self, name):
        file = str(self.log.parent / f'{name}.png')
        self.execute('screendump', filename=file, format='png')

    def writes(self):
        return {row['device']: row['stats']['wr_operations']
                for row in self.execute('query-blockstats')
                if row.get('device') in ('usbdisk', 'internal', 'extra')}

    def check_writes(self, changed=False):
        after = self.writes()
        for device, count in self.before.items():
            if device == 'usbdisk' and changed:
                require(after[device] > count, 'Expected USB writes')
            else:
                require(after[device] == count, f'Unexpected write to {device} in {self.log}')

    def key(self, key):
        self.execute('human-monitor-command', **{'command-line': f'sendkey {key} 35'})
        time.sleep(.085)

    def type(self, text):
        for char in text:
            self.key('shift-' + char.lower() if 'A' <= char <= 'Z' else KEYS.get(char, char))

    def wait(self, marker, start=0, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            added = self.text()[start:]
            if 'panic:' in added or 'EXCEPTION' in added:
                break
            if marker in added:
                return added
            if self.process.poll() is not None:
                break
            time.sleep(.08)
        raise RuntimeError(f'Missing {marker!r} in {self.log}\n{self.text()[-1500:]}')

    def command(self, command, expected='', marker=PROMPT, timeout=60):
        start = len(self.text())
        self.type(command + '\n')
        reply = self.wait(marker, start, timeout)
        require(expected in reply, f'{command!r} expected {expected!r}\n{reply}')
        return reply

    def shutdown(self, persistent=False, changed=False):
        self.check_writes(changed)
        output = self.command('shutdown', marker='Shutdown: requesting UEFI power off')
        require(self.process.wait(timeout=15) == 0, 'Shutdown failed')
        if persistent:
            require('USB: cache synchronized before shutdown' in output, 'No USB flush')


@contextmanager
def guest(tmp, out, name, choice, reverse=False, extra=False, split=False, large=False, kvm=False, selfhost=False):
    log = out / f'{name}.log'
    log.write_bytes(b'')
    qmp = tmp / 'monitor.sock'
    qmp.unlink(missing_ok=True)
    command = machine(tmp / 'usb.img', reverse=reverse, split=split, large=large, kvm=kvm,
                      qhd=True, selfhost=selfhost)
    command += [
        '-display', 'none', '-serial', f'file:{log}', '-qmp', f'unix:{qmp},server=on,wait=off',
        '-drive', f'file={tmp}/internal.img,format=raw,if=none,id=internal',
        '-device', 'nvme,drive=internal,serial=must-stay-unused',
    ]
    if extra:
        command += ['-drive', f'file={tmp}/extra.img,format=raw,if=none,id=extra',
                    '-device', 'usb-storage,bus=xhci.0,drive=extra,port=8']
    with (out / f'{name}-qemu.log').open('w') as messages:
        process = subprocess.Popen(command, stdout=messages, stderr=messages)
        try:
            deadline = time.monotonic() + 20
            while not qmp.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f'QEMU failed to start. See {messages.name}')
                time.sleep(.05)
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(10)
                connection.connect(str(qmp))
                with connection.makefile('rwb', buffering=0) as stream:
                    json.loads(stream.readline())
                    vm = Session(process, stream, log)
                    vm.execute('qmp_capabilities')
                    vm.wait(MENU)
                    vm.before = vm.writes()
                    devices = {'usbdisk', 'internal'} | ({'extra'} if extra else set())
                    require(set(vm.before) == devices, f'Missing disk stats {vm.before}')
                    if name == 'workspace':
                        vm.screen('menu')
                    vm.key(choice)
                    if split:
                        vm.wait('No filesystem mounted. Safe to power off.')
                    else:
                        vm.wait('HARDWARE TEST READY' if choice == '1' else PROMPT)
                    vm.check_writes()
                    if large:
                        require('2 boot keyboard(s) ready' in vm.text(), 'Second boot keyboard was not armed')
                    yield vm
                    for forbidden in ['NVMe: Init', 'jihoo NVMe boot', 'panic:', 'EXCEPTION', '[SMP] AP ']:
                        require(forbidden not in vm.text(), f'{name}: unexpected {forbidden}')
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def digest(path, offset=0, length=None):
    result = hashlib.sha256()
    with path.open('rb') as source:
        source.seek(offset)
        while length is None or length:
            data = source.read(1024 * 1024 if length is None else min(length, 1024 * 1024))
            if not data:
                require(length is None, 'Unexpected short disk image')
                break
            result.update(data)
            if length is not None:
                length -= len(data)
    return result.digest()


def host(command, *args):
    return subprocess.check_output([TOOL, command, *args], text=True)


def workspace(tmp, out, files, large, kvm, selfhost):
    compiler = 'jihoo ' in files
    note = 'saved on usb\n안녕하세요 한글'
    with guest(tmp, out, 'workspace', '3', large=large, kvm=kvm, selfhost=selfhost) as vm:
        for marker in ['USB: mounted boot drive KAGUYA', 'GOP: 2560 x 1440',
                       'display: selected gop (2x)', 'USB workspace. Files persist']:
            require(marker in vm.text(), f'Missing {marker!r}')
        vm.screen('workspace')
        vm.command('jogak status', 'net=none')
        vm.command('df', '\nusb  ')
        vm.command('cat welcome.txt', 'Welcome to your kaguyaOS USB workspace.')
        vm.command('cd work')
        vm.command('edit usb-note', marker='edit: Ctrl-S save, Ctrl-Q quit')
        vm.type('saved on usb\n')
        vm.key('ctrl-k')
        vm.type('dkssudgktpdy gksrmf')
        vm.key('ctrl-s')
        time.sleep(.45)
        vm.screen('editor')
        start = len(vm.text())
        vm.key('ctrl-q')
        vm.wait(PROMPT, start)
        vm.command('cat usb-note | cat > copied')
        vm.command('cat copied', '\n' + note)
        if compiler:
            free = next(row for row in vm.command('df', '\nusb  ').splitlines() if row.startswith('usb  '))
            vm.command('run main.jh Jihoo', 'Hello, Jihoo!', timeout=120)
            vm.command('df', free)
            vm.command('jihoo build --freestanding main.jh -o hello', '[elf] exit 0', timeout=120)
            vm.command('./hello usb', 'Hello, usb!')
        if 'busybox ' in files:
            vm.command('ls -1 | sort', 'usb-note\n')
            start = time.monotonic()
            vm.command('sleep 1', '[elf] exit 0', timeout=10)
            require(time.monotonic() - start >= 1.25, 'sleep returned without waiting')
            for command in ('sleep 15', 'busybox cat'):
                start = len(vm.text())
                vm.command(command, marker='[elf] loaded')
                vm.key('ctrl-c')
                require('[elf] exit 130' in vm.wait(PROMPT, start, 8), f'Could not interrupt {command}')
                vm.command('status', '\n130\n')
        vm.command('sync', 'Storage synchronized.')
        vm.screen('development')
        if selfhost:
            proof = guest_selfhost.build(vm.command)
            vm.screen('selfhost')
        vm.shutdown(persistent=True, changed=True)
    disk = tmp / 'usb.img'
    host('check-usb', disk)
    host('extract-usb', disk, 'work/usb-note', tmp / 'note')
    require((tmp / 'note').read_bytes() == note.encode(), 'Host extraction failed')
    if selfhost:
        for name in ('jihoo2', 'jihoo3'):
            host('extract-usb', disk, f'qa-selfhost/{name}', tmp / name)
            require(((tmp / name).stat().st_size, digest(tmp / name).hex()) == proof,
                    f'Host readback of {name} disagrees with the guest')
    # Start a new QEMU process with the two root ports reversed.
    with guest(tmp, out, 'reboot', '3', reverse=True, large=large, kvm=kvm, selfhost=selfhost) as vm:
        require('USB: mounted boot drive KAGUYA' in vm.text(), 'USB remount failed')
        vm.command('cat work/usb-note', '\n' + note)
        vm.command('cat work/copied', '\n' + note)
        if compiler:
            vm.command('work/hello again', 'Hello, again!')
        vm.screen('reboot')
        if selfhost:
            guest_selfhost.after_reboot(vm.command, proof)
            vm.screen('selfhost-reboot')
        vm.shutdown(persistent=True)
    print('Korean input, USB save, pipes, host extraction, cold reboot, reversed ports and clean shutdown passed', flush=True)


def isolation(tmp, out, data_start, data_length, kvm):
    disk = tmp / 'usb.img'
    before = digest(disk, data_start, data_length)
    with guest(tmp, out, 'diagnostic', '1', kvm=kvm) as vm:
        require('xHCI:' not in vm.text(), 'Unexpected xHCI during diagnostic')
        vm.screen('diagnostic')
    with guest(tmp, out, 'split', '3', split=True, kvm=kvm) as vm:
        require('USB workspace stopped' in vm.text() and PROMPT not in vm.text(),
                'Missing guidance for keyboard on a different controller')
        vm.screen('split')
    with guest(tmp, out, 'temporary', '2', kvm=kvm) as vm:
        require('Temporary RAM disk' in vm.text() and 'USB mass storage ready' not in vm.text(),
                'Isolated shell accessed storage')
        vm.command('write temp unsaved')
        vm.command('df', '\nram  ')
        vm.command('sync', 'RAM disk is temporary.')
        vm.shutdown()
    with guest(tmp, out, 'multiple', '3', extra=True, kvm=kvm) as vm:
        require('USB workspace unavailable: multiple or unsupported USB disks' in vm.text()
                and 'Temporary RAM disk' in vm.text(),
                'Second disk did not disable persistence')
        vm.command('write temp unsaved')
        vm.shutdown()
    require(before == digest(disk, data_start, data_length), 'Isolated mode changed workspace')
    # Corrupt the shell without changing any FAT metadata. The recovery
    # environment needs to be executable even when the on-disk shell is not.
    with disk.open('r+b') as stream:
        stream.seek(data_start + 65 * 512)
        entry = stream.read(32)
        require(entry.startswith(b'init.kef\0'), 'Expected shell as the first file')
        first = int.from_bytes(entry[22:24], 'little')
        offset = data_start + 81 * 512 + (first - 2) * 4096
        stream.seek(offset)
        require(stream.read(3) == b'KEF', 'Expected a KEF in the shell cluster')
        stream.seek(offset)
        stream.write(b'X')
    with guest(tmp, out, 'broken-shell', '3', kvm=kvm) as vm:
        require('USB workspace unavailable: invalid shell' in vm.text(), 'Invalid shell accepted')
        vm.command('df', '\nram  ')
        vm.shutdown()
    with disk.open('r+b') as stream:
        stream.seek(offset)
        stream.write(b'K')
    require(before == digest(disk, data_start, data_length), 'Recovery rewrote bad shell')
    # Damage a live chain on the disposable copy only. Boot must fail over to RAM.
    with disk.open('r+b') as stream:
        stream.seek(data_start + 512 + 4)
        stream.write(b'\x02\x00')
    before = digest(disk, data_start, data_length)
    with guest(tmp, out, 'recovery', '3', kvm=kvm) as vm:
        require('Temporary RAM disk' in vm.text() and 'USB workspace unavailable:' in vm.text()
                and 'USB: mounted boot drive' not in vm.text(),
                'Bad FAT should disable persistence')
        vm.command('write temp unsaved')
        vm.screen('recovery')
        vm.shutdown()
    require(before == digest(disk, data_start, data_length), 'Recovery rewrote corrupt workspace')
    print('Diagnostic, split controllers, temporary shell, ambiguous USB, bad shell and bad FAT stayed isolated', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--large-workspace', action='store_true',
                        help='test the two workspace boots on Q35 with 32 GiB, 12 CPUs and four controllers')
    parser.add_argument('--kvm', action='store_true',
                        help='use KVM and the host CPU for all guests')
    parser.add_argument('--selfhost', action='store_true',
                        help='build Jihoo twice with the compiler sources on the USB image')
    args = parser.parse_args()
    base = workspace_dir(args.selfhost)
    image = (args.image or base / 'kaguya-usb.img').resolve()
    require(image.is_file(), 'Expected a regular USB image')
    host('check-usb', image)
    files = host('list-usb', image)
    if args.selfhost:
        require('compiler/' in files.splitlines(), 'Build the image with KAGUYA_JIHOO=selfhost')
    layout = json.loads(subprocess.check_output(['sfdisk', '--json', image]))['partitiontable']
    data = layout['partitions'][1]
    start, size = data['start'] * 512, data['size'] * 512
    out = (args.output or base / 'smoke').resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='kaguya-usb-') as folder:
        tmp = Path(folder)
        disk = tmp / 'usb.img'
        subprocess.run(['cp', '--reflink=auto', '--sparse=always', image, disk], check=True)
        for filename in ['internal.img', 'extra.img']:
            with (tmp / filename).open('xb') as fake:
                fake.write(b'untouched')
                fake.truncate(16 * 1024 * 1024)
        before = digest(tmp / 'internal.img')
        workspace(tmp, out, files, args.large_workspace, args.kvm, args.selfhost)
        isolation(tmp, out, start, size, args.kvm)
        for name in ['internal.img', 'extra.img']:
            require(digest(tmp / name) == before, f'Unexpected write to {name}')
        for offset, length in [(0, start), (image.stat().st_size - 33 * 512, 33 * 512)]:
            require(digest(image, offset, length) == digest(disk, offset, length), 'GPT or ESP changed')
    print(f'Boot files, GPT, second USB and NVMe unchanged. Logs and screenshots in {out}')


if __name__ == '__main__':
    main()

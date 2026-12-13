#!/usr/bin/env python3
"""Run after build-system-menu.sh and build-kef-tool.sh. Uses only disposable disks."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
MENU = 'Choose 1 or 2. Press Esc to return to firmware.'
SEED = r'Loading \EFI\KAGUYA\SEED.EFI'
GUEST = 'Loading /build/os.efi from NVMe'
RETURN = 'Kernel returned UEFI status 0'


def payload(path, label):
    source = path.with_suffix('.jh')
    source.write_text(f'#![uefi]\nfn main() {{ println("{label} started") }}\n')
    subprocess.run(['bash', '-ec', 'source tools/jihoo-env.sh; "$JIHOO_BIN" build -O2 "$1" -o "$2"',
                    'payload', source, path], cwd=ROOT, check=True)


def boot(directory, drives, steps):
    serial = directory / 'serial.log'
    serial.write_bytes(b'')
    command = [
        'qemu-system-x86_64', '-bios', os.environ['OVMF_BIOS'], '-m', '256',
        '-snapshot', '-no-reboot', '-nic', 'none', '-display', 'none',
        '-serial', f'file:{serial}', '-monitor', 'none', '-qmp', 'stdio',
        '-drive', f'format=raw,file=fat:ro:{directory / "esp"}',
        '-drive', f'format=raw,file=fat:ro:{directory / "other"}',
    ]
    if os.access('/dev/kvm', os.R_OK | os.W_OK):
        command += ['-accel', 'kvm']
    for index, (kind, image) in enumerate(drives):
        command += ['-drive', f'format=raw,file={image},if=none,id=test{index}',
                    '-device', f'{kind},drive=test{index},serial=TEST{index}']
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def qmp(name, **arguments):
        process.stdin.write(json.dumps({'execute': name, 'arguments': arguments}) + '\n')
        process.stdin.flush()
        for line in process.stdout:
            response = json.loads(line)
            if 'error' in response:
                raise RuntimeError(response)
            if 'return' in response:
                return response['return']
        raise RuntimeError('QEMU exited before replying')

    def counters():
        stats = [item['stats'] for item in qmp('query-blockstats') if item.get('device', '').startswith('test')]
        assert len(stats) == len(drives), stats
        assert not any(disk['wr_bytes'] for disk in stats), 'firmware wrote to a test disk'
        return sum(disk['rd_bytes'] for disk in stats)

    def wait_for(marker, offset):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            output = serial.read_text(errors='replace')
            if marker in output[offset:]:
                return output.index(marker, offset) + len(marker)
            if process.poll() is not None:
                break
            time.sleep(.05)
        raise RuntimeError(f'Expected {marker!r} after {steps!r}\n{output[-1800:]}')

    try:
        qmp('qmp_capabilities')
        offset = wait_for(MENU, 0)
        reads = counters()
        for key, *markers in steps:
            qmp('send-key', keys=[{'type': 'qcode', 'data': key}], **{'hold-time': 20})
            for marker in markers:
                offset = wait_for(marker, offset)
            after = counters()
            if key == '2' and GUEST in markers:
                assert after > reads, 'guest image did not come from the test disk'
            if key in ('ret', '1'):
                assert after == reads, 'seed choice touched a test disk'
            if key == '2' and (len(drives) != 1 or drives[0][0] != 'nvme'):
                assert after == reads, 'menu read an unrelated or ambiguous disk'
            reads = after
    finally:
        if process.poll() is None:
            process.stdin.write('{"execute":"quit"}\n')
            process.stdin.flush()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdin.close()
        process.stdout.close()


def main():
    with tempfile.TemporaryDirectory(prefix='kaguya-system-menu-') as tmp:
        directory = Path(tmp)
        efi = directory / 'esp/EFI'
        (efi / 'BOOT').mkdir(parents=True)
        (efi / 'KAGUYA').mkdir()
        shutil.copyfile(ROOT / 'target/system-menu/BOOTX64.EFI', efi / 'BOOT/BOOTX64.EFI')
        seed = efi / 'KAGUYA/SEED.EFI'
        guest = directory / 'guest.efi'
        payload(seed, 'Seed payload')
        payload(guest, 'Guest payload')
        other = directory / 'other/EFI/KAGUYA'
        other.mkdir(parents=True)
        shutil.copyfile(seed, other / 'SEED.EFI')
        disk = directory / 'guest.img'
        with disk.open('wb') as image:
            image.truncate(256 * 1024 * 1024)

        def tool(command, *args):
            subprocess.run([ROOT / 'target/jihoo-tools/kef-tool', command, disk, *args],
                           check=True, stdout=subprocess.DEVNULL)

        def replace(data):
            guest.write_bytes(data)
            tool('insert', guest, '/build/os.efi')

        drive = ('nvme', disk)
        recovery = ('ret', SEED, 'Seed payload started', RETURN)

        def failure(message, drives=(drive,)):
            boot(directory, drives, [('2', MENU, message), recovery])

        tool('format-large')
        tool('mkdir', '/build')
        failure('Missing /build/os.efi.')
        tool('insert', guest, '/build/os.efi')
        success = ('2', GUEST, 'Guest payload started', RETURN)
        boot(directory, [drive], [recovery, ('1', *recovery[1:]), success, ('esc', 'Returning to firmware.')])
        failure('No NVMe namespace.', [('virtio-blk-pci', disk)])
        second = directory / 'second.img'
        with second.open('wb') as image:
            image.truncate(disk.stat().st_size)
        failure('More than one NVMe namespace.', [drive, ('nvme', second)])

        # Neither a driver nor an oversized image should reach StartImage.
        valid = guest.read_bytes()
        with guest.open('r+b') as file:
            file.truncate(32 * 1024 * 1024 + 1)
        tool('insert', guest, '/build/os.efi')
        failure('Invalid /build/os.efi size.')
        optional = struct.unpack_from('<I', valid, 60)[0] + 24
        for offset, value in [(68, 11), (56, 128 * 1024 * 1024), (32, 0)]:
            bad = bytearray(valid)
            struct.pack_into('<I', bad, optional + offset, value)
            replace(bad)
            failure('Cannot load /build/os.efi as an x86-64 UEFI application.')
        replace(valid)
        # A seed on a different ESP must not satisfy this menu's seed path.
        seed.unlink()
        boot(directory, [drive], [('1', SEED, r'Missing \EFI\KAGUYA\SEED.EFI'), success])
        shutil.copyfile(other / 'SEED.EFI', seed)

        # Move the guest to the very last directory slot and data cluster.
        # Both exceed the limits of the legacy layout.
        low = 256 * 512 + 32
        high = 320 * 512 - 32
        last = 0xfeff
        with disk.open('r+b') as image:
            image.seek(low)
            entry = bytearray(image.read(32))
            first = struct.unpack_from('<H', entry, 22)[0]
            image.seek((320 + (first - 2) * 8) * 512)
            data = image.read(4096)
            image.seek((320 + (last - 2) * 8) * 512)
            image.write(data)
            image.seek(512 + first * 2)
            link = image.read(2)
            image.seek(512 + last * 2)
            image.write(link)
            struct.pack_into('<H', entry, 22, last)
            image.seek(high)
            image.write(entry)
        failure('Invalid KAGFATLG metadata.')  # Duplicate guest.
        with disk.open('r+b') as image:
            image.seek(low)
            image.write(bytes(32))
            image.seek(512 + first * 2)
            image.write(bytes(2))
        boot(directory, [drive], [success])
        with disk.open('r+b') as image:
            image.seek(512 + last * 2)
            image.write(last.to_bytes(2, 'little'))  # Cyclic chain.
        failure('Invalid KAGFATLG metadata.')
        tool('format')
        failure('Expected a KAGFATLG volume.')
        with disk.open('r+b') as image:
            image.write(bytes(512))
        failure('Invalid KAGFATLG volume.')
    print('System menu passed seed and guest launches, read-only checks, Esc and error recovery')


if __name__ == '__main__':
    main()

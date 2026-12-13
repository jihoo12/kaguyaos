#!/usr/bin/env python3
"""Test the USB boot menu with OVMF and a disposable, read-only EFI directory."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
MENU = 'Choose 1, 2 or 3'


def test_boot(directory, keys, marker):
    serial = directory / 'serial.log'
    serial.write_bytes(b'')
    command = [
        'qemu-system-x86_64', '-bios', os.environ['OVMF_BIOS'], '-m', '256',
        '-snapshot', '-no-reboot', '-nic', 'none', '-display', 'none',
        '-serial', f'file:{serial}', '-monitor', 'stdio',
        '-device', 'qemu-xhci,id=xhci,msi=off,msix=off',
        '-drive', f'format=raw,file=fat:ro:{directory / "esp"},if=none,id=esp',
        '-device', 'usb-storage,bus=xhci.0,drive=esp,bootindex=1',
        '-device', 'usb-kbd,bus=xhci.0',
        '-drive', f'format=raw,file=fat:ro:{directory / "other"}',
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)

    def wait_for(target, offset):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            output = serial.read_text(errors='replace')
            if target in output[offset:]:
                return output.index(target, offset) + len(target)
            if process.poll() is not None:
                break
            time.sleep(.1)
        raise RuntimeError(f'Expected {target!r} after {keys!r}\n{output[-1800:]}')

    def send(message):
        process.stdin.write((message + '\n').encode())
        process.stdin.flush()

    try:
        offset = wait_for(MENU, 0)
        for key, expected in keys:
            send('sendkey ' + key)
            offset = wait_for(expected, offset)
        if marker:
            wait_for(marker, offset)
    finally:
        if process.poll() is None:
            send('quit')
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdin.close()


def main():
    with tempfile.TemporaryDirectory(prefix='kaguya-menu-') as tmp:
        directory = Path(tmp)
        efi = directory / 'esp/EFI'
        (efi / 'BOOT').mkdir(parents=True)
        (efi / 'KAGUYA').mkdir()
        shutil.copyfile(ROOT / 'target/usb-menu/BOOTX64.EFI', efi / 'BOOT/BOOTX64.EFI')
        for mode, name in [('hardware-test', 'TEST'), ('hardware-shell', 'SHELL')]:
            shutil.copyfile(ROOT / f'target/{mode}/esp/EFI/BOOT/BOOTX64.EFI', efi / f'KAGUYA/{name}.EFI')
        # This file on a second drive must never satisfy a missing menu entry.
        other = directory / 'other/EFI/KAGUYA'
        other.mkdir(parents=True)
        shutil.copyfile(efi / 'KAGUYA/TEST.EFI', other / 'WORK.EFI')
        for key in ['ret', '1']:
            test_boot(directory, [(key, r'Loading \EFI\KAGUYA\TEST.EFI')], 'HARDWARE TEST READY')
        test_boot(directory, [('3', r'Missing file \EFI\KAGUYA\WORK.EFI'),
                              ('2', r'Loading \EFI\KAGUYA\SHELL.EFI')], 'kaguya>')
        # Exercise the third path with a harmless diagnostic payload.
        shutil.copyfile(efi / 'KAGUYA/TEST.EFI', efi / 'KAGUYA/WORK.EFI')
        test_boot(directory, [('3', r'Loading \EFI\KAGUYA\WORK.EFI')], 'HARDWARE TEST READY')
        test_boot(directory, [('esc', 'Returning to firmware.')], None)
    print('USB menu passed Enter, 1, 2, 3, Esc and missing-file recovery on the boot volume')


if __name__ == '__main__':
    main()

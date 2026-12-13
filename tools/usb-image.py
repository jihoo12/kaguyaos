#!/usr/bin/env python3
"""Assemble a new GPT USB image using only temporary regular files."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

SECTOR = 512
MIB = 2048
ESP = 128 * MIB
DATA = 65 * MIB
DATA_TYPE = '5547414b-4159-534f-a716-4b4147464154'
FILES = {
    'BOOT/BOOTX64.EFI': 'usb-menu/BOOTX64.EFI',
    'KAGUYA/TEST.EFI': 'hardware-test/esp/EFI/BOOT/BOOTX64.EFI',
    'KAGUYA/SHELL.EFI': 'hardware-shell/esp/EFI/BOOT/BOOTX64.EFI',
    'KAGUYA/WORK.EFI': 'jihoo-kernel/usb-workspace/os.efi',
}


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def make_esp(image):
    with image.open('xb') as esp:
        esp.truncate(ESP * SECTOR)
    run('mformat', '-i', image, '-F', '-H', str(MIB), '-v', 'KAGUYABOOT', '::')
    run('mmd', '-i', image, '::/EFI', '::/EFI/BOOT', '::/EFI/KAGUYA')
    for name, source in FILES.items():
        original = Path('target') / source
        run('mcopy', '-i', image, original, '::/EFI/' + name)
        result = subprocess.check_output(['mtype', '-i', image, '::/EFI/' + name])
        if result != original.read_bytes():
            raise SystemExit(f'Failed ESP readback for {name}')


def assemble(directory, sectors):
    if not MIB + ESP + DATA + 33 <= sectors <= 0xffffffff:
        raise SystemExit('USB capacity must fit both partitions and 32-bit LBAs')
    data = directory / 'data.img'
    if not data.is_file() or data.stat().st_size != DATA * SECTOR:
        raise SystemExit('Expected a prepared 65 MiB data image')
    esp = directory / 'esp.img'
    make_esp(esp)
    image = directory / 'kaguya-usb.img'
    with image.open('xb') as f:
        f.truncate(sectors * SECTOR)
        run('sfdisk', '--no-reread', '--no-tell-kernel', '--quiet', image, text=True,
            input=f'label: gpt\n\nstart={MIB}, size={ESP}, type=uefi, name="BOOT"\n'
                  f'start={MIB + ESP}, size={DATA}, type={DATA_TYPE}, name="KAGUYA"\n')
        for start, source in [(MIB, esp), (MIB + ESP, data)]:
            f.seek(start * SECTOR)
            with source.open('rb') as part:
                shutil.copyfileobj(part, f, 1024 * 1024)
        f.flush()
        os.fsync(f.fileno())
    run('sfdisk', '--verify', image)


if __name__ == '__main__':
    assemble(Path(sys.argv[1]), int(sys.argv[2]))

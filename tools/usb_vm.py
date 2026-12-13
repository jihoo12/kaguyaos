#!/usr/bin/env python3
"""Boot a kaguyaOS USB image in a window without attaching any host devices."""
import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'target/jihoo-tools/kef-tool'


def workspace_dir(selfhost):
    return ROOT / ('target/selfhost' if selfhost else 'target/usb-workspace')


def machine(disk, *, snapshot=False, kvm=False, large=False, split=False, reverse=False,
            qhd=False, selfhost=False):
    disk_port, key_port = (7, 2) if reverse else (2, 7)
    cpu = 'host' if kvm else ('max' if large else 'qemu64,+rdrand')
    memory = os.environ.get('KAGUYA_MEMORY', '1024' if selfhost else '512')
    width, height = (2560, 1440) if qhd else (1280, 720)
    path = str(disk).replace(',', ',,')
    command = [
        'qemu-system-x86_64', '-bios', os.environ['OVMF_BIOS'],
        '-accel', 'kvm' if kvm else 'tcg', '-cpu', cpu,
        '-m', '32G' if large else memory, '-smp', '12' if large else '2',
        '-no-reboot', '-vga', 'none', '-nic', 'none',
        '-device', f'VGA,xres={width},yres={height},vgamem_mb=64',
        '-device', 'qemu-xhci,id=xhci,p2=8,p3=0,msi=off,msix=off',
        '-drive', f'file={path},format=raw,if=none,id=usbdisk' + (',snapshot=on' if snapshot else ''),
        '-device', f'usb-storage,bus=xhci.0,drive=usbdisk,port={disk_port},bootindex=1,removable=on',
        '-device', 'usb-mouse,bus=xhci.0,port=6',
    ]
    if split:
        command += ['-device', 'qemu-xhci,id=other,p2=8,p3=0,msi=off,msix=off']
    controller = 'other' if split else 'xhci'
    keyboards = [f'usb-kbd,bus={controller}.0,port={key_port}']
    if large:
        command += ['-machine', 'q35']
        # QEMU delivers input to the last keyboard. Exercise both the
        # earlier and later root port across the two cold boots.
        keyboards.insert(1 if reverse else 0, 'usb-kbd,bus=xhci.0,port=8')
        for index in range(1, 4):
            command += ['-device', f'qemu-xhci,id=spare{index},p2=2,p3=2']
    for keyboard in keyboards:
        command += ['-device', keyboard]
    return command


def check_image(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f'Expected a regular USB image at {path}')
    subprocess.run([TOOL, 'check-usb', path], check=True)


def session_image(seed, session):
    if not session.exists():
        check_image(seed)
        session.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=session.parent) as directory:
            copy = Path(directory) / 'session.img'
            subprocess.run(['cp', '--reflink=auto', '--sparse=always', seed, copy], check=True)
            copy.chmod(0o600)
            os.link(copy, session)
    if session.is_symlink() or session.stat().st_nlink != 1 or (seed.exists() and session.samefile(seed)):
        raise ValueError('The persistent session must be a separate, private file')
    return session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, help='regular image to boot or seed a new session')
    parser.add_argument('--selfhost', action='store_true',
                        help='use the compiler image and session in target/selfhost with 1 GiB of RAM')
    parser.add_argument('--session', action='store_true',
                        help='keep changes in session.img in the selected workspace across runs')
    parser.add_argument('--kvm', action='store_true', help='use KVM and the host CPU model')
    parser.add_argument('--qhd', action='store_true', help='request 2560x1440 instead of 1280x720')
    parser.add_argument('--headless', action='store_true', help='use the QEMU monitor on stdin and serial on stdout')
    args = parser.parse_args()
    if not os.environ.get('OVMF_BIOS'):
        parser.error('Set OVMF_BIOS or enter nix develop first')
    base = workspace_dir(args.selfhost)
    seed = (args.image or base / 'kaguya-usb.img').absolute()
    path = session_image(seed, base / 'session.img') if args.session else seed
    check_image(path)
    with path.open('r+b' if args.session else 'rb') as disk:
        if not stat.S_ISREG(os.fstat(disk.fileno()).st_mode):
            raise ValueError('Refusing a non-file image')
        print(f'Keeping changes in {path}' if args.session else 'Disposable snapshot. Changes disappear on exit.', flush=True)
        command = machine(f'/proc/self/fd/{disk.fileno()}', snapshot=not args.session,
                          kvm=args.kvm, qhd=args.qhd, selfhost=args.selfhost)
        if args.headless:
            command += ['-display', 'none', '-serial', 'mon:stdio']
        else:
            command += ['-serial', 'stdio']
        subprocess.run(command, pass_fds=(disk.fileno(),), check=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f'usb_vm: {error}')

#!/usr/bin/env python3
"""Install, verify or read a kaguyaOS USB workspace on Linux."""
import argparse
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BY_ID = Path('/dev/disk/by-id')
TOOL = ROOT / 'target/jihoo-tools/kef-tool'
BLOCK = 'org.freedesktop.UDisks2.Block'
CHUNK = 1024 * 1024
SECTOR = 512


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


@dataclass(frozen=True)
class Medium:
    node: Path
    rdev: int
    sequence: int
    size: int
    model: str


def validate_drive(drive, writing=True):
    require(drive['type'] == 'disk' and drive['tran'] == 'usb' and drive['rm'],
            'Select a removable, whole USB disk')
    require(not writing or not drive['ro'], 'Selected USB device is read-only')
    require(drive['log-sec'] == SECTOR, 'The USB driver requires 512-byte logical sectors')
    for entry in [drive, *drive.get('children', [])]:
        require(not any(entry['mountpoints']), f'Unmount {entry["name"]} first')
        if entry is not drive:
            require(entry['type'] == 'part' and not entry.get('children'),
                    'USB has dependent volumes in use')


def identify(path, writing=True):
    # No device guessing by /dev/sdX letter, position or first removable disk.
    require(path.parent == BY_ID and path.name.startswith('usb-') and path.is_symlink(),
            'Use the exact whole disk link /dev/disk/by-id/usb-... (no partition suffix)')
    node = path.resolve(strict=True)
    require(node.parent == Path('/dev') and node.is_block_device(), 'Not a block device')
    drive, = json.loads(subprocess.check_output([
        'lsblk', '--json', '--bytes', '--paths', '--output',
        'NAME,RM,RO,SIZE,TYPE,TRAN,LOG-SEC,MODEL,MOUNTPOINTS', node]))['blockdevices']
    validate_drive(drive, writing)
    require(drive['name'] == str(node), 'Unexpected device name')
    sysfs = Path('/sys/class/block') / node.name
    require(any(part.startswith('usb') for part in sysfs.resolve(strict=True).parts),
            'Missing USB bus in device path')
    return Medium(node, node.stat().st_rdev, int((sysfs / 'diskseq').read_text()),
                  drive['size'], drive['model'] or '(unknown)')


def plan(image, size):
    info = os.fstat(image.fileno())
    require(stat.S_ISREG(info.st_mode), 'Source must be a regular image file')
    require(size == info.st_size,
            f'Capacity mismatch. Build the USB image for {size // SECTOR} sectors')
    # Inspect the same open file even if the path changes during preflight.
    fd = image.fileno()
    source = f'/proc/self/fd/{fd}'
    subprocess.run([TOOL, 'check-usb', source], pass_fds=(fd,), check=True)
    layout = json.loads(subprocess.check_output(['sfdisk', '--json', source],
                                                pass_fds=(fd,)))['partitiontable']
    esp, data = layout['partitions']
    require(layout['sectorsize'] == 512 and esp['start'] == 2048 and esp['size'] == 128 * 2048
            and data['start'] == esp['start'] + esp['size'] and data['size'] == 65 * 2048,
            'Unexpected kaguyaOS image geometry')
    for path in ['BOOT/BOOTX64.EFI', 'KAGUYA/TEST.EFI', 'KAGUYA/SHELL.EFI', 'KAGUYA/WORK.EFI']:
        payload = subprocess.check_output(
            ['mtype', '-i', f'{source}@@{esp["start"] * SECTOR}', '::/EFI/' + path], pass_fds=(fd,))
        require(payload.startswith(b'MZ') and len(payload) > 512, f'Invalid EFI payload {path}')
    # The middle gap contains no partition. Replace the two GPT copies,
    # protective MBR, reserved boot area, FAT32 ESP and KAGFAT data in full.
    end = (data['start'] + data['size']) * SECTOR
    backup = size - 33 * SECTOR
    require(end <= backup, 'Backup table overlaps data')
    return [(0, end), (backup, size)]


def open_udisks(node, writing):
    from gi.repository import Gio, GLib
    connection = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    flags = os.O_EXCL | os.O_CLOEXEC
    options = {'flags': GLib.Variant('i', flags)}
    try:
        reply, fds = connection.call_with_unix_fd_list_sync(
            'org.freedesktop.UDisks2', '/org/freedesktop/UDisks2/block_devices/' + node.name,
            BLOCK, 'OpenDevice', GLib.Variant('(sa{sv})', ('rw' if writing else 'r', options)),
            GLib.VariantType.new('(h)'), Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION,
            180000, None, None)
    except GLib.Error as error:
        raise OSError(f'UDisks could not open {node}: {error.message}') from error
    return fds.get(reply.unpack()[0])


@contextmanager
def exclusive(path, expected, writing):
    flags = os.O_EXCL | os.O_CLOEXEC | (os.O_RDWR if writing else os.O_RDONLY)
    try:
        fd = os.open(expected.node, flags)
    except PermissionError:
        print('Waiting for desktop authorization to open the USB drive.', flush=True)
        fd = open_udisks(expected.node, writing)
    try:
        info = os.fstat(fd)
        require(stat.S_ISBLK(info.st_mode) and info.st_rdev == expected.rdev,
                'Open device does not match the selected USB')
        # Linux BLKGETDISKSEQ, BLKGETSIZE64 and BLKSSZGET on x86_64.
        sequence = int.from_bytes(fcntl.ioctl(fd, 0x80081280, bytes(8)), 'little')
        size = int.from_bytes(fcntl.ioctl(fd, 0x80081272, bytes(8)), 'little')
        sector = int.from_bytes(fcntl.ioctl(fd, 0x1268, bytes(4)), 'little')
        require(identify(path, writing) == expected and sequence == expected.sequence and
                size == expected.size and sector == SECTOR, 'Media changed after preflight')
        yield fd
    finally:
        os.close(fd)


def chunks(fd, ranges):
    for start, end in ranges:
        while start < end:
            length = min(CHUNK, end - start)
            data = os.pread(fd, length, start)
            require(len(data) == length, f'Short read at byte {start}')
            yield start, data
            start += length


def checksum(fd, ranges, readback=None):
    result = hashlib.sha256()
    for offset, data in chunks(fd, ranges):
        result.update(data)
        if readback is not None:
            readback.seek(offset)
            require(readback.write(data) == len(data), 'Short write to readback image')
    return result.hexdigest()


def transfer(image_fd, target_fd, ranges, expected, writing, readback=None):
    if writing:
        for offset, data in chunks(image_fd, ranges):
            require(os.pwrite(target_fd, data, offset) == len(data), f'Short write at byte {offset}')
        os.fsync(target_fd)
        os.posix_fadvise(target_fd, 0, 0, os.POSIX_FADV_DONTNEED)
    require(checksum(target_fd, ranges, readback) == expected, 'USB readback mismatch')
    if readback is not None:
        readback.flush()
        os.fsync(readback.fileno())
        require(checksum(readback.fileno(), ranges) == expected, 'Saved readback image mismatch')
    print('Verified both GPT copies, the EFI partition and the complete KAGUYA partition.')


def read_files(fd, directory, extract):
    subprocess.run([TOOL, 'check-usb', '-'], stdin=fd, check=True)
    command = ['extract-usb', '-', *extract] if extract else ['list-usb', '-', directory]
    subprocess.run([TOOL, *command], stdin=fd, check=True)


def refresh(path, medium):
    # Partition events alone can leave an old whole-disk ISO label in udev.
    # Rescan only after exclusive close, without a second desktop prompt.
    try:
        require(identify(path, False) == medium, 'USB changed after verification')
        subprocess.run(['gdbus', 'call', '--system', '--dest', 'org.freedesktop.UDisks2',
                        '--object-path', '/org/freedesktop/UDisks2/block_devices/' + medium.node.name,
                        '--method', BLOCK + '.Rescan', "{'auth.no_user_interaction': <true>}"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=15)
    except (OSError, ValueError, subprocess.SubprocessError):
        print('USB verified. Reconnect the drive if Linux still shows an old label.', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('device', type=Path, help='whole disk link under /dev/disk/by-id/usb-*')
    parser.add_argument('--image', type=Path, help='source for preflight, --erase or --verify')
    parser.add_argument('--readback', type=Path, help='save verified regions to a new sparse image for QEMU')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--erase', action='store_true', help='replace all existing partitions and install')
    action.add_argument('--verify', action='store_true', help='compare an installed drive to the fresh image')
    action.add_argument('--list', metavar='DIR', nargs='?', const='/', help='list files on the USB read-only')
    action.add_argument('--extract', metavar=('PATH', 'NEW_FILE'), nargs=2, help='copy one USB file to the host')
    args = parser.parse_args()
    if args.readback and not (args.erase or args.verify):
        parser.error('--readback requires --erase or --verify')
    reading = args.list is not None or args.extract is not None
    if reading and args.image:
        parser.error('file access uses the live drive and takes no --image')
    medium = identify(args.device, not (reading or args.verify))
    print(f'{medium.node}  {medium.model}  {medium.size // SECTOR} sectors', flush=True)
    if reading:
        with exclusive(args.device, medium, False) as fd:
            read_files(fd, args.list, args.extract)
        return
    path = args.image or ROOT / 'target/usb-workspace/kaguya-usb.img'
    require(path.is_file(), 'Build a regular USB workspace image first')
    with path.open('rb') as image:
        ranges = plan(image, medium.size)
        expected = checksum(image.fileno(), ranges)
        print(f'SHA256 of image regions to install: {expected}', flush=True)
        if not (args.erase or args.verify):
            print('Preflight only. Nothing was written.')
            return
        with exclusive(args.device, medium, args.erase) as fd:
            with args.readback.open('x+b') if args.readback else nullcontext() as saved:
                if args.erase:
                    print('Replacing USB partitions and verifying the result. Keep the drive connected.', flush=True)
                transfer(image.fileno(), fd, ranges, expected, args.erase, saved)
    if args.erase:
        refresh(args.device, medium)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, ImportError) as error:
        sys.exit(f'install-usb: {error}')

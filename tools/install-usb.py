#!/usr/bin/env python3
"""Install, maintain, verify or read a kaguyaOS USB workspace on Linux."""
import argparse
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BY_ID = Path('/dev/disk/by-id')
TOOL = ROOT / 'target/jihoo-tools/kef-tool'
BLOCK = 'org.freedesktop.UDisks2.Block'
CHUNK = 1024 * 1024
SECTOR = 512
ESP_START = 2048 * SECTOR
ESP_SIZE = 128 * 2048 * SECTOR
ESP_END = ESP_START + ESP_SIZE
WORK = 'KAGUYA/WORK.EFI'
SHELL = 'KAGUYA/SHELL.EFI'
EFI_FILES = ('BOOT/BOOTX64.EFI', 'KAGUYA/TEST.EFI', SHELL, WORK)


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
    require(layout['sectorsize'] == SECTOR and esp['start'] * SECTOR == ESP_START and esp['size'] * SECTOR == ESP_SIZE
            and data['start'] == esp['start'] + esp['size'] and data['size'] == 65 * 2048,
            'Unexpected kaguyaOS image geometry')
    for path in EFI_FILES:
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


def validate_workspace_efi(data, name=WORK):
    """Check the PE32+ envelope and the kernel's exact embedded program table."""
    require(name in (WORK, SHELL), 'Unexpected EFI update target')
    require(512 < len(data) <= ESP_SIZE and data.startswith(b'MZ'), f'Invalid {name} size or DOS header')
    pe, = struct.unpack_from('<I', data, 60)
    require(64 <= pe <= len(data) - 24 and data[pe:pe + 4] == b'PE\0\0', 'Invalid PE header')
    machine, count, optional_size, flags = struct.unpack_from('<HH12xHH', data, pe + 4)
    optional = pe + 24
    sections = optional + optional_size
    require(machine == 0x8664 and (flags & 0x2002) == 2 and 1 <= count <= 96 and
            optional_size >= 112 and sections + 40 * count <= len(data), 'Not an x64 executable')
    magic, = struct.unpack_from('<H', data, optional)
    entry, = struct.unpack_from('<I', data, optional + 16)
    page, alignment = struct.unpack_from('<II', data, optional + 32)
    image_size, headers = struct.unpack_from('<II', data, optional + 56)
    subsystem, = struct.unpack_from('<H', data, optional + 68)
    directories, = struct.unpack_from('<I', data, optional + 108)
    require(magic == 0x20b and subsystem == 10 and 112 + 8 * directories <= optional_size and
            sections + 40 * count <= headers <= len(data), 'Expected a PE32+ EFI application')
    require(512 <= alignment <= 65536 and alignment & (alignment - 1) == 0 and
            page >= alignment and page & (page - 1) == 0 and
            image_size % page == headers % alignment == 0, f'Invalid {name} alignment')
    programs = ['init', 'ls', 'cat', 'write', 'rm']
    if name == WORK:
        programs.append('edit')
    # build-jihoo-kernel.sh places four u64 fields per program directly
    # before the names and KEF files. The two kernels have different tables.
    first = data.find(b'init.kef\0KEF\x01')
    table = first - 32 * len(programs)
    image_base, = struct.unpack_from('<Q', data, optional + 24)
    embedded = None
    executable = False
    for index in range(count):
        size, address, length, offset, attrs = struct.unpack_from('<IIII12xI', data, sections + 40 * index + 8)
        require(address >= headers and address % page == 0 and address + max(size, length) <= image_size and
                (length == 0 or (headers <= offset <= len(data) - length and offset % alignment == 0)),
                f'Invalid {name} section')
        if attrs & 0x20000000 and address <= entry < address + min(size, length):
            executable = True
        if offset <= table < first < offset + length:
            embedded = image_base + address - offset, offset + length
    require(executable and embedded is not None, f'Expected a bootable kernel with embedded programs in {name}')
    base, end = embedded
    pos = first
    for index, program in enumerate(programs):
        label = (program + '.kef').encode('ascii')
        pointer, size, payload, count = struct.unpack_from('<QQQQ', data, table + index * 32)
        start = pos + len(label) + 1
        require(pointer == base + pos and size == len(label) and payload == base + start and
                count >= 20 and start + count <= end and data.startswith(label + b'\0KEF\x01', pos),
                f'Wrong embedded program table for {name} at {program}.kef')
        entry, code, memory, stored = struct.unpack_from('<IIII', data, start + 4)
        require(entry < memory and stored <= memory and 20 <= code and code + stored == count,
                f'Malformed embedded program in {name}')
        pos = start + count


def esp_files(path):
    subprocess.run(['fsck.fat', '-n', path], stdout=subprocess.DEVNULL, check=True)
    listing = subprocess.check_output(['mdir', '-a', '-s', '-b', '-i', path, '::/'], text=True)
    expected = ['::/EFI/', '::/EFI/BOOT/', '::/EFI/KAGUYA/'] + ['::/EFI/' + name for name in EFI_FILES]
    require(sorted(listing.splitlines()) == sorted(expected), 'Unexpected EFI partition contents')
    return {name: hashlib.sha256(subprocess.check_output(['mtype', '-i', path, '::/EFI/' + name])).digest()
            for name in EFI_FILES}


def changed_sectors(offset, old, new):
    # Group adjacent writes without including any unchanged sectors in a run.
    start = None
    for pos in range(0, len(old), SECTOR):
        if old[pos:pos + SECTOR] != new[pos:pos + SECTOR]:
            if start is None:
                start = pos
        elif start is not None:
            yield offset + start, new[start:pos]
            start = None
    if start is not None:
        yield offset + start, new[start:]


@dataclass(frozen=True)
class WorkspaceUpdate:
    before: str
    after: str
    changes: tuple


def stage_kernel(directory, name, kernel):
    kernel = Path(kernel)
    require(kernel.is_file(), f'{name} must be a regular file')
    with kernel.open('rb') as source:
        info = os.fstat(source.fileno())
        require(stat.S_ISREG(info.st_mode) and 512 < info.st_size <= ESP_SIZE, f'Invalid {name} file')
        payload = source.read(info.st_size)
        require(len(payload) == info.st_size, f'Short read of {name}')
    validate_workspace_efi(payload, name)
    candidate = directory / Path(name).name
    candidate.write_bytes(payload)
    os.utime(candidate, ns=(info.st_mtime_ns, info.st_mtime_ns))
    return candidate, hashlib.sha256(payload).digest()


def prepare_update(image_fd, ranges, before, kernel, shell=None):
    with tempfile.TemporaryDirectory(prefix='kaguya-efi-') as directory:
        directory = Path(directory)
        replacements = {WORK: stage_kernel(directory, WORK, kernel)}
        if shell is not None:
            replacements[SHELL] = stage_kernel(directory, SHELL, shell)
        esp = directory / 'esp.img'
        with esp.open('xb') as output:
            for _, data in chunks(image_fd, [(ESP_START, ESP_END)]):
                require(output.write(data) == len(data), 'Short write to temporary ESP')
        files = esp_files(esp)
        for name, (candidate, digest) in replacements.items():
            if files[name] == digest:
                continue
            # mtools only sees regular files inside this private directory.
            subprocess.run(['mcopy', '-m', '-o', '-i', esp, candidate, '::/EFI/' + name], check=True)
            files[name] = digest
        require(esp.stat().st_size == ESP_SIZE and esp_files(esp) == files,
                'Updated ESP failed readback or another EFI file changed')
        changes = []
        result = hashlib.sha256()
        # Hash the complete prospective image in the same order as transfer().
        regions = [(0, ESP_START), (ESP_START, ESP_END), (ESP_END, ranges[0][1]), *ranges[1:]]
        with esp.open('rb') as staged:
            for offset, old in chunks(image_fd, regions):
                if ESP_START <= offset < ESP_END:
                    new = staged.read(len(old))
                    require(len(new) == len(old), 'Short read of temporary ESP')
                    if new != old:
                        changes.extend(changed_sectors(offset, old, new))
                    result.update(new)
                else:
                    result.update(old)
    require(checksum(image_fd, ranges) == before, 'Baseline changed during staging')
    return WorkspaceUpdate(before, result.hexdigest(), tuple(changes))


def apply_update(image_fd, target_fd, ranges, update, readback=None):
    require(not os.path.samestat(os.fstat(image_fd), os.fstat(target_fd)), 'Refusing to overwrite the baseline')
    require(checksum(image_fd, ranges) == update.before, 'Baseline changed before update')
    require(checksum(target_fd, ranges) == update.before,
            'Installed GPT, ESP or KAGUYA differs from the baseline. Nothing was written.')
    for offset, data in update.changes:
        require(ESP_START <= offset and offset + len(data) <= ESP_END and
                offset % SECTOR == len(data) % SECTOR == 0, 'Invalid EFI write range')
    if update.changes:
        if stat.S_ISBLK(os.fstat(target_fd).st_mode):
            print('Updating EFI files. Keep the drive connected until verification finishes.', flush=True)
        # The kernel payloads follow the FAT and directories in the stock ESP.
        for offset, data in reversed(update.changes):
            require(os.pwrite(target_fd, data, offset) == len(data), f'Short EFI write at byte {offset}')
        os.fsync(target_fd)
        os.posix_fadvise(target_fd, 0, 0, os.POSIX_FADV_DONTNEED)
    transfer(image_fd, target_fd, ranges, update.after, False, readback)


def preview_update(original, kernel, destination, shell=None):
    """Build a new sparse test image without opening a drive or using UDisks."""
    original, kernel, destination = map(Path, (original, kernel, destination))
    require(original.is_file(), 'Expected a regular baseline image')
    with original.open('rb') as image:
        ranges = plan(image, os.fstat(image.fileno()).st_size)
        before = checksum(image.fileno(), ranges)
        update = prepare_update(image.fileno(), ranges, before, kernel, shell)
        with destination.open('x+b') as output:
            require(checksum(image.fileno(), ranges, output) == before, 'Baseline changed while copying')
            output.flush()
            apply_update(image.fileno(), output.fileno(), ranges, update)
    return update.after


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
    # In particular, require the complete spelling of --erase.
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('device', type=Path, nargs='?', help='whole disk link under /dev/disk/by-id/usb-*')
    parser.add_argument('--image', type=Path, help='source image or exact pre-update baseline')
    parser.add_argument('--readback', type=Path, help='save verified regions to a new sparse image for QEMU')
    parser.add_argument('--preview-update', type=Path, metavar='NEW_IMAGE',
                        help='test the EFI replacement in a new regular image without opening a drive')
    parser.add_argument('--update-shell-efi', type=Path, metavar='SHELL.EFI',
                        help='also update the temporary shell with --update-workspace-efi')
    parser.add_argument('--expect-updated-sha256', metavar='HASH',
                        help='require the updated regions to match a previously tested preview')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--erase', action='store_true', help='replace all existing partitions and install')
    action.add_argument('--verify', action='store_true', help='compare an installed drive to the fresh image')
    action.add_argument('--update-workspace-efi', type=Path, metavar='WORK.EFI',
                        help='replace the workspace kernel on an exact match for --image')
    action.add_argument('--list', metavar='DIR', nargs='?', const='/', help='list files on the USB read-only')
    action.add_argument('--extract', metavar=('PATH', 'NEW_FILE'), nargs=2, help='copy one USB file to the host')
    args = parser.parse_args()
    updating = args.update_workspace_efi is not None
    if args.update_shell_efi is not None and not updating:
        parser.error('--update-shell-efi requires --update-workspace-efi')
    if updating and not args.image:
        parser.error('--update-workspace-efi requires --image with the original verified baseline')
    if args.preview_update is not None:
        if not updating or args.device or args.readback or args.expect_updated_sha256 is not None:
            parser.error('--preview-update takes --image, --update-workspace-efi and optional --update-shell-efi')
        digest = preview_update(args.image, args.update_workspace_efi, args.preview_update, args.update_shell_efi)
        print(f'Preview ready. Updated SHA256: {digest}', flush=True)
        return
    if args.device is None:
        parser.error('a whole USB disk link is required unless using --preview-update')
    if args.expect_updated_sha256 is not None and not updating:
        parser.error('--expect-updated-sha256 requires --update-workspace-efi')
    if args.readback and not (args.erase or args.verify or updating):
        parser.error('--readback requires --erase, --verify or --update-workspace-efi')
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
        print(f'SHA256 of source image regions: {expected}', flush=True)
        if not (args.erase or args.verify or updating):
            print('Preflight only. Nothing was written.')
            return
        if updating:
            update = prepare_update(image.fileno(), ranges, expected, args.update_workspace_efi, args.update_shell_efi)
            sectors = sum(len(data) for _, data in update.changes) // SECTOR
            print(f'EFI update changes {sectors} ESP sectors. Updated SHA256: {update.after}', flush=True)
            if args.expect_updated_sha256 is not None:
                require(args.expect_updated_sha256.lower() == update.after,
                        'Staged EFI update differs from the expected preview. Nothing was written.')
        with exclusive(args.device, medium, args.erase or updating) as fd:
            with args.readback.open('x+b') if args.readback else nullcontext() as saved:
                if updating:
                    apply_update(image.fileno(), fd, ranges, update, saved)
                    return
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

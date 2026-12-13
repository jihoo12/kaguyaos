#!/usr/bin/env python3
"""Exercise the installer with a built image and a sparse regular file as the sink."""
import argparse
from contextlib import nullcontext, redirect_stderr
from dataclasses import replace
from pathlib import Path
import io
import os
import runpy
import sys
import subprocess
import tempfile
from unittest.mock import Mock, patch

installer = runpy.run_path(str(Path(__file__).with_name('install-usb.py')))


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise RuntimeError(f'Unexpected acceptance by {fn.__name__}')


def update_tests(image, source, target, ranges, digest, paired=False):
    source_fd, target_fd = source.fileno(), target.fileno()
    start, end = installer['ESP_START'], installer['ESP_END']
    checksum = installer['checksum']
    prepare = installer['prepare_update']
    apply = installer['apply_update']
    validate = installer['validate_workspace_efi']
    def efi(path, name):
        return subprocess.check_output(['mtype', '-i', f'{path}@@{start}', '::/EFI/' + name])

    original = efi(image, installer['WORK'])
    temporary = efi(image, installer['SHELL'])
    validate(original)
    validate(temporary, installer['SHELL'])
    refused(validate, temporary)
    refused(validate, original, installer['SHELL'])
    refused(validate, temporary, 'KAGUYA/TEST.EFI')
    for offset in [temporary.index(b'init.kef\0KEF\x01') - 32 * 5, temporary.index(b'ls.kef\0KEF\x01'),
                   temporary.index(b'write.kef\0KEF\x01') + len(b'write.kef\0') + 16]:
        invalid = bytearray(temporary)
        invalid[offset] ^= 1
        refused(validate, invalid, installer['SHELL'])
    pe = int.from_bytes(original[60:64], 'little')
    optional = pe + 24
    sections = optional + int.from_bytes(original[pe + 20:pe + 22], 'little')
    for offset, value in [(0, b'NA'), (60, b'\xff' * 4), (pe, b'NO'), (pe + 4, b'\0\0'),
                          (optional, b'\0\0'), (optional + 68, b'\0\0'), (optional + 16, b'\0' * 4),
                          (sections + 20, b'\xff' * 4), (original.index(b'edit.kef\0KEF\x01'), b'X')]:
        invalid = bytearray(original)
        invalid[offset:offset + len(value)] = value
        refused(validate, invalid)
    refused(validate, original[:-1])
    refused(validate, b'MZ')
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        kernel, preview, readback = folder / 'new.efi', folder / 'preview.img', folder / 'readback.img'
        # Change the COFF timestamp without altering the executable code.
        payload = bytearray(original)
        payload[pe + 8] ^= 1
        kernel.write_bytes(payload)
        shell = None
        extra = []
        if paired:
            shell = folder / 'shell.efi'
            temporary = bytearray(temporary)
            shell_pe = int.from_bytes(temporary[60:64], 'little')
            temporary[shell_pe + 8] ^= 1
            shell.write_bytes(temporary)
            extra = ['--update-shell-efi', str(shell)]
            refused(prepare, source_fd, ranges, digest, kernel, kernel)
            refused(prepare, source_fd, ranges, digest, shell, kernel)
        update = prepare(source_fd, ranges, digest, kernel, shell)
        assert update.changes and update.before == digest and update.after != digest
        run = subprocess.run

        def corrupt_another_file(args, **kwargs):
            result = run(args, **kwargs)
            if args[0] == 'mcopy':
                other = 'KAGUYA/TEST.EFI' if paired else installer['SHELL']
                run([*args[:-1], '::/EFI/' + other], check=True)
            return result

        with patch('subprocess.run', side_effect=corrupt_another_file):
            refused(prepare, source_fd, ranges, digest, kernel, shell)
        with patch('os.pwrite') as write:
            refused(apply, target_fd, target_fd, ranges, update)
            refused(apply, source_fd, target_fd, ranges, replace(update, before='changed'))
            for change in [(start - 512, bytes(512)), (end, bytes(512)), (start + 1, bytes(512)),
                           (start, bytes(1))]:
                refused(apply, source_fd, target_fd, ranges, replace(update, changes=(*update.changes, change)))
            write.assert_not_called()
        write = os.pwrite
        for location in [510, 512, start, start + 32768, end, ranges[0][1] - 1, ranges[1][0], ranges[1][1] - 1]:
            byte = os.pread(target_fd, 1, location)
            write(target_fd, bytes([byte[0] ^ 1]), location)
            with patch('os.pwrite') as writes:
                refused(apply, source_fd, target_fd, ranges, update)
                writes.assert_not_called()
            write(target_fd, byte, location)
        for result in [lambda *_: 0, lambda _, data, __: len(data)]:
            with patch('os.pwrite', side_effect=result):
                refused(apply, source_fd, target_fd, ranges, update)
        assert checksum(target_fd, ranges) == digest

        main = installer['main']
        args = ['installer', '--image', str(image), '--update-workspace-efi', str(kernel),
                *extra, '--preview-update', str(preview)]
        no_device = Mock(side_effect=AssertionError('preview touched a device'))
        with patch.dict(main.__globals__, identify=no_device, exclusive=no_device, open_udisks=no_device):
            if paired:
                with patch.object(sys, 'argv', ['installer', '--image', str(image), *extra,
                                               '--preview-update', str(preview)]), redirect_stderr(io.StringIO()):
                    try:
                        main()
                    except SystemExit as error:
                        assert error.code == 2
                    else:
                        raise RuntimeError('Shell-only update accepted')
            with patch.object(sys, 'argv', args):
                main()
        with preview.open('rb') as output:
            assert checksum(output.fileno(), ranges) == update.after
        medium = installer['Medium'](Path('file-only'), 0, 123, image.stat().st_size, 'regular file')
        argv = ['installer', 'file-only', '--image', str(image), '--update-workspace-efi', str(kernel),
                *extra, '--readback', str(readback), '--expect-updated-sha256', update.after]
        recorded = set()

        def checked_write(fd, data, offset):
            assert fd == target_fd and offset % 512 == len(data) % 512 == 0
            assert start <= offset < offset + len(data) <= end
            old = os.pread(fd, len(data), offset)
            for i in range(0, len(data), 512):
                assert old[i:i + 512] != data[i:i + 512] and offset + i not in recorded
                recorded.add(offset + i)
            return write(fd, data, offset)

        exclusive = Mock(return_value=nullcontext(target_fd))
        refresh = Mock(side_effect=AssertionError('unexpected rescan'))
        with patch.dict(main.__globals__, identify=lambda *_: medium, exclusive=exclusive, refresh=refresh), \
                patch('os.pwrite', side_effect=checked_write):
            with patch.object(sys, 'argv', [*argv[:-1], digest]):
                refused(main)
            exclusive.assert_not_called()
            with patch.object(sys, 'argv', argv):
                main()
            exclusive.assert_called_once_with(Path('file-only'), medium, True)
        assert recorded and len(recorded) == sum(len(data) for _, data in update.changes) // 512
        assert checksum(source_fd, ranges) == digest and checksum(target_fd, ranges) == update.after
        unchanged = [(0, start), (end, ranges[0][1]), ranges[1]]
        assert checksum(source_fd, unchanged) == checksum(target_fd, unchanged)
        if ranges[0][1] < ranges[1][0]:
            assert os.pread(target_fd, 1, ranges[0][1]) == b'x'
        with readback.open('rb') as output:
            assert installer['plan'](output, image.stat().st_size) == ranges
            assert checksum(output.fileno(), ranges) == update.after
            assert efi(readback, installer['WORK']) == payload
            assert efi(readback, installer['SHELL']) == temporary
            for name in ['BOOT/BOOTX64.EFI', 'KAGUYA/TEST.EFI']:
                assert efi(readback, name) == efi(image, name)
            same = prepare(output.fileno(), ranges, update.after, kernel, shell)
            assert not same.changes and same.before == same.after
            with patch('os.pwrite') as writes:
                apply(output.fileno(), target_fd, ranges, same)
                writes.assert_not_called()
    updated = 'WORK.EFI and SHELL.EFI' if paired else 'WORK.EFI'
    print(f'{updated} passed preconditions, changed-sector boundaries, preview and readback checks')


def main():
    cli = installer['main']
    for short in ('--er', '--eras', '--update-workspace'):
        args = ['installer', 'file-only', '--image', 'baseline.img', short]
        if short == '--update-workspace':
            args.append('WORK.EFI')
        with patch.object(sys, 'argv', args), patch('sys.stderr'), patch.dict(cli.__globals__, identify=Mock(
                side_effect=AssertionError('abbreviated write action reached device lookup'))):
            try:
                cli()
            except SystemExit as error:
                assert error.code == 2
            else:
                raise RuntimeError('Accepted an abbreviated write option')
    drive = dict(name='test', type='disk', tran='usb', rm=True, ro=False,
                 mountpoints=[], **{'log-sec': 512})
    validate = installer['validate_drive']
    validate(drive)
    validate(dict(drive, ro=True), writing=False)
    child = dict(name='test1', type='part', mountpoints=[])
    validate(dict(drive, children=[child]))
    for invalid in [dict(tran='nvme'), dict(rm=False), dict(type='part'), dict(ro=True),
                    {'log-sec': 4096}, dict(mountpoints=['/']),
                    dict(children=[dict(child, mountpoints=['/run/media/usb'])]),
                    dict(children=[dict(child, children=[dict(type='crypt')])])]:
        refused(validate, {**drive, **invalid})
    for invalid in ['/dev/nvme0n1', '/dev/sda', '/dev/disk/by-id/nvme-a', '/tmp/usb-test']:
        refused(installer['identify'], Path(invalid))
    refresh = installer['refresh']
    medium = installer['Medium'](Path('/dev/sdz'), 44, 10, 2048, 'test')
    with patch.dict(refresh.__globals__, identify=lambda *_: medium), patch('subprocess.run') as rescan:
        refresh(Path('usb-test'), medium)
        command = rescan.call_args.args[0]
        if not any(arg.endswith('/sdz') for arg in command) or 'auth.no_user_interaction' not in command[-1]:
            raise RuntimeError('Unexpected rescan target or flags')
        rescan.reset_mock()
        changed = installer['Medium'](medium.node, 44, 11, 2048, 'test')
        refresh(Path('usb-test'), changed)
        rescan.assert_not_called()

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, default=installer['ROOT'] / 'target/usb-workspace/kaguya-usb.img')
    image = parser.parse_args().image
    if not image.is_file():
        raise RuntimeError('Tests require a regular image file')
    size = image.stat().st_size
    with image.open('rb') as source, tempfile.TemporaryFile() as target:
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / 'note'
            read_files = installer['read_files']
            read_files(source.fileno(), 'work', None)
            read_files(source.fileno(), None, ['welcome.txt', destination])
            if destination.read_bytes() != (installer['ROOT'] / 'examples/usb-welcome.txt').read_bytes():
                raise RuntimeError('Extracted file differs from the installed example')
            try:
                read_files(source.fileno(), None, ['welcome.txt', destination])
            except subprocess.CalledProcessError:
                pass
            else:
                raise RuntimeError('Extraction overwrote an existing file')
        refused(installer['plan'], source, size - 512)
        ranges = installer['plan'](source, size)
        digest = installer['checksum'](source.fileno(), ranges)
        target.truncate(size)
        gap = ranges[0][1]
        if gap < ranges[1][0]:
            os.pwrite(target.fileno(), b'x', gap)
        args = source.fileno(), target.fileno(), ranges, digest
        copy = installer['transfer']
        refused(copy, *args, False)
        with patch('os.pwrite', return_value=0):
            refused(copy, *args, True)
        with tempfile.TemporaryFile() as saved:
            copy(*args, True, saved)
            if os.fstat(saved.fileno()).st_size != size:
                raise RuntimeError('Incorrect readback size')
            if gap < ranges[1][0] and os.pread(saved.fileno(), 1, gap) != b'\0':
                raise RuntimeError('Read back unallocated bytes')
            if installer['checksum'](saved.fileno(), ranges) != digest:
                raise RuntimeError('Invalid readback image')
        if gap < ranges[1][0] and os.pread(target.fileno(), 1, gap) != b'x':
            raise RuntimeError('Touched unallocated range')
        copy(*args, False)
        for location in [510, 2048 * 512, (1 + 128) * 1024 * 1024, size - 512]:
            value = os.pread(source.fileno(), 1, location)
            os.pwrite(target.fileno(), bytes([value[0] ^ 1]), location)
            refused(copy, *args, False)
            os.pwrite(target.fileno(), value, location)
        update_tests(image, source, target, ranges, digest)
        copy(*args, True)
        update_tests(image, source, target, ranges, digest, paired=True)
    print('Installer checks passed for target identity, mounts, size, short writes and byte readback')


if __name__ == '__main__':
    main()

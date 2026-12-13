#!/usr/bin/env python3
"""Exercise the installer with a built image and a sparse regular file as the sink."""
from pathlib import Path
import os
import runpy
import subprocess
import tempfile
from unittest.mock import patch

installer = runpy.run_path(str(Path(__file__).with_name('install-usb.py')))


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise RuntimeError(f'Unexpected acceptance by {fn.__name__}')


def main():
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

    image = installer['ROOT'] / 'target/usb-workspace/kaguya-usb.img'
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
    print('Installer checks passed for target identity, mounts, size, short writes and byte readback')


if __name__ == '__main__':
    main()

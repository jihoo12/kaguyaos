#!/usr/bin/env python3
"""Exercise USB placement diagnostics against synthetic Linux sysfs trees."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import io
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


main = runpy.run_path(str(Path(__file__).with_name('usb-ports.py')))['main']


def attributes(path, **fields):
    path.mkdir(parents=True, exist_ok=True)
    for field, value in fields.items():
        (path / field).write_text(f'{value}\n', encoding='ascii')


class Placement(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)
        self.root, self.dev = self.base / 'sys', self.base / 'dev'
        for folder in ('bus/pci/devices', 'bus/usb/devices', 'class/block'):
            (self.root / folder).mkdir(parents=True)
        (self.dev / 'disk/by-id').mkdir(parents=True)
        # Create in reverse order, with unrelated controllers and a second domain.
        self.pci('0000:01:00.0', '0x0c0320')
        self.other = self.pci('0001:01:00.0') / 'usb8'
        self.second = self.pci('0000:0e:00.3') / 'usb1'
        self.first = self.pci('0000:0c:00.0') / 'usb3'

    def pci(self, address, code='0x0c0330'):
        path = self.root / 'devices' / address
        attributes(path, **{'class': code})
        (self.root / 'bus/pci/devices' / address).symlink_to(path)
        return path

    def device(self, parent, name, classes, speed):
        path = parent / name
        attributes(path, speed=speed, bNumInterfaces=len(classes), serial='PRIVATE')
        (self.root / 'bus/usb/devices' / name).symlink_to(path)
        for n, codes in enumerate(classes):
            interface = path / f'{name}:1.{n}'
            attributes(interface, bInterfaceNumber=n, bAlternateSetting=0, bInterfaceClass=codes[0],
                       bInterfaceSubClass=codes[1], bInterfaceProtocol=codes[2])
            (self.root / 'bus/usb/devices' / interface.name).symlink_to(interface)
        return path

    def keyboard(self, parent=None, name='3-7', speed='1.5'):
        device = self.device(parent or self.first, name, [('03', '00', '00'), ('03', '01', '01')], speed)
        interface = device / f'{name}:1.1'
        attributes(interface / 'ep_81', bEndpointAddress=81, bmAttributes='03', wMaxPacketSize='0008', bInterval=10)
        return interface

    def disk(self, parent=None, name='3-2', node='sda', speed='480', protocol='50', lun=0):
        device = self.device(parent or self.first, name, [('08', '06', protocol)], speed)
        interface = device / f'{name}:1.0'
        attributes(interface, bNumEndpoints=2)
        for addr in ('81', '02'):
            attributes(interface / f'ep_{addr}', bEndpointAddress=addr, bmAttributes='02',
                       wMaxPacketSize='0040' if speed == '12' else '0200', bInterval=0)
        scsi = interface / 'host6' / 'target6:0:0' / f'6:0:0:{lun}'
        attributes(scsi, type=0)
        block = scsi / 'block' / node
        attributes(block, size=60125184, ro=0)
        attributes(block / 'queue', logical_block_size=512)
        (block / 'device').symlink_to(scsi)
        (self.root / 'class/block' / node).symlink_to(block)
        return interface, block

    def check(self, status, *args):
        output = StringIO()
        original = io.open

        def read_only(file, mode='r', *args, **kwargs):
            self.assertIn(self.root, Path(file).parents)
            self.assertNotIn(Path(file).name, ('serial', 'product', 'manufacturer'))
            self.assertEqual(mode, 'r')
            return original(file, mode, *args, **kwargs)

        with redirect_stdout(output), redirect_stderr(output), \
                patch('builtins.open', read_only), patch('io.open', read_only), \
                patch('os.open', side_effect=AssertionError('unexpected low-level open')):
            try:
                actual = main(list(map(str, args)), self.root, self.dev)
            except SystemExit as error:
                actual = error.code
        text = output.getvalue()
        self.assertEqual(actual, status, text)
        self.assertNotIn('PRIVATE', text)
        self.assertNotIn(str(self.base), text)
        self.assertNotIn('sda', text)
        return text

    def test_controller_order_composite_keyboard_and_whole_disk_alias(self):
        self.keyboard()
        self.keyboard(name='3-9', speed='12')
        self.disk()
        self.disk(self.other, '8-4', 'sdb')
        alias = self.dev / 'disk/by-id/usb-PRIVATE'
        alias.symlink_to('../../sda')
        out = self.check(0, alias)
        self.assertIn('xHCI #0  0000:0c:00.0', out)
        self.assertIn('xHCI #1  0000:0e:00.3', out)
        self.assertNotIn('xHCI #2', out)
        self.assertIn('480 Mb/s  direct  BOT disk (requested)', out)
        self.assertEqual(out.count('direct  boot keyboard'), 2)
        self.assertIn('PASS', out)
        self.assertIn('matches --controller 0', self.check(1, '--controller', 1))
        self.assertIn('No such', self.check(1, '--controller', 2))

    def test_split_and_requested_controller(self):
        self.disk(speed='12')
        self.keyboard(self.second, '1-1')
        self.assertIn('Connect a boot keyboard', self.check(1))
        self.assertIn('Connect the workspace disk', self.check(1, '--controller', 1))
        self.disk(self.second, '1-2', 'sdb')
        self.check(0, '--controller', 1, self.dev / 'sdb')
        self.check(1, '--controller', 1, self.dev / 'sda')
        self.keyboard()
        self.check(0, self.dev / 'sda')
        self.assertIn('matches --controller 1', self.check(1, self.dev / 'sdb'))

    def test_hub_and_superspeed_are_ignored(self):
        hub = self.device(self.first, '3-3', [('09', '00', '00')], '480')
        self.keyboard(hub, '3-3.1')
        self.disk(hub, '3-3.2', 'sdb')
        self.disk(self.first.parent / 'usb4', '4-1', 'sdc', speed='5000')
        out = self.check(1)
        self.assertIn('via hub', out)
        self.assertIn('5000 Mb/s', out)
        self.assertIn('downstream ports unsupported', out)
        self.keyboard()
        self.check(1)
        self.disk()
        self.check(0)
        self.check(1, self.dev / 'sdb')
        self.check(1, self.dev / 'sdc')

    def test_additional_direct_storage_blocks_even_if_target_is_known(self):
        self.keyboard()
        self.disk()
        extra, _ = self.disk(name='3-5', node='sdb')
        self.assertIn('Multiple direct', self.check(1, self.dev / 'sda'))
        attributes(extra, bInterfaceProtocol='62')
        self.assertIn('Multiple direct', self.check(1))

    def test_storage_endpoints_and_interfaces(self):
        self.keyboard()
        interface, _ = self.disk(protocol='62')
        self.assertIn('SCSI/BOT', self.check(1))
        attributes(interface, bInterfaceProtocol='50', bAlternateSetting=1)
        self.check(1)
        attributes(interface, bAlternateSetting=0)
        attributes(interface / 'ep_81', wMaxPacketSize='0040')
        self.check(1)
        attributes(interface / 'ep_81', wMaxPacketSize='0200', bEndpointAddress='01')
        self.check(1)
        attributes(interface / 'ep_81', bEndpointAddress='81')
        self.check(0)
        attributes(interface, bNumEndpoints=3)
        self.check(1)
        attributes(interface, bNumEndpoints=2)
        attributes(interface.parent, bNumInterfaces=2)
        attributes(interface.parent / '3-2:1.1', bInterfaceClass='03', bInterfaceSubClass='01',
                   bInterfaceProtocol='01', bAlternateSetting=0)
        self.check(1)

    def test_disk_geometry_and_lun(self):
        self.keyboard()
        _, block = self.disk()
        attributes(block / 'queue', logical_block_size=4096)
        self.assertIn('512-byte', self.check(1))
        attributes(block / 'queue', logical_block_size=512)
        attributes(block, ro=1)
        self.assertIn('read-only', self.check(1))
        attributes(block, ro=0, size=2**32)
        self.assertIn('32-bit', self.check(1))
        attributes(block, size=0)
        self.check(1)
        attributes(block, size=2**32 - 1)
        self.check(0)
        attributes(block / 'device', type=5)
        self.assertIn('LUN 0', self.check(1))
        (self.root / 'class/block/sda').unlink()
        self.assertIn('no whole SCSI disk', self.check(1))

    def test_nonzero_lun(self):
        self.keyboard()
        self.disk(lun=1)
        self.assertIn('LUN 0', self.check(1))

    def test_incomplete_or_malformed_keyboard(self):
        interface = self.keyboard()
        self.disk()
        attributes(interface / 'ep_81', bInterval=0)
        self.assertIn('interrupt endpoint', self.check(1))
        attributes(interface, bInterfaceProtocol='02')
        self.check(1)
        attributes(interface, bInterfaceProtocol='01', bAlternateSetting=1)
        self.check(1)
        (interface / 'bInterfaceClass').unlink()
        self.check(2)

    def test_invalid_input_never_echoes_identifiers(self):
        self.keyboard()
        self.disk()
        for path in ('sda1', 'sdb', 'nvme0n1', 'disk/by-id/usb-PRIVATE', 'user/PRIVATE'):
            self.check(2, self.dev / path)
        alias = self.dev / 'disk/by-id/usb-PRIVATE-part1'
        alias.symlink_to('../../sda1')
        self.check(2, alias)
        self.check(2, '--controller', -1)
        self.check(2, '--controller', 'PRIVATE')
        self.check(2, 'PRIVATE', 'PRIVATE')
        attributes(self.first / '3-2', speed='PRIVATE')
        self.check(2)


if __name__ == '__main__':
    unittest.main()

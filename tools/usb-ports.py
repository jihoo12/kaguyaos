#!/usr/bin/env python3
"""Check Linux USB port placement for kaguyaOS menu option 3 without opening any disk."""
import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import sys


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes bad arguments, including by-id serials.
        self.print_usage(sys.stderr)
        self.exit(2, 'Expected a nonnegative controller index and at most one whole USB disk.\n')


def disk_name(path, dev):
    if path.parent == dev / 'disk/by-id' and path.name.startswith('usb-'):
        # Read just the udev symlink. Never open or stat its target.
        path = Path(os.path.normpath(path.parent / os.readlink(path)))
    if path.parent != dev or not re.fullmatch('sd[a-z]+', path.name):
        raise ValueError
    return path.name


def number(path, base=10):
    return int(path.read_text(encoding='ascii').strip(), base)


def disk_problem(nodes):
    if not nodes:
        return 'no whole SCSI disk detected'
    if len(nodes) != 1:
        return 'multiple logical units'
    node, = nodes
    if number(node / 'device/type') != 0 or not (node / 'device').resolve(strict=True).name.endswith(':0'):
        return 'requires a direct-access disk at LUN 0'
    if number(node / 'queue/logical_block_size') != 512:
        return 'requires 512-byte logical sectors'
    if not 0 < number(node / 'size') <= 0xffffffff:
        return 'capacity outside 32-bit sector range'
    if number(node / 'ro') != 0:
        return 'read-only disk'
    return ''


def endpoints(interface):
    for ep in interface.glob('ep_*'):
        address = number(ep / 'bEndpointAddress', 16)
        if address & 0x70 or not address & 15:
            continue
        yield (bool(address & 128), number(ep / 'bmAttributes', 16),
               number(ep / 'wMaxPacketSize', 16), number(ep / 'bInterval', 16))


def keyboard(interface):
    return any(incoming and attr & 3 == 3 and 8 <= packet <= 1024 and interval
               for incoming, attr, packet, interval in endpoints(interface))


def storage(interface, speed):
    packets = (512,) if speed == '480' else (8, 16, 32, 64)
    pair = list(endpoints(interface))
    return (number(interface / 'bInterfaceNumber', 16) == 0
            and number(interface / 'bNumEndpoints', 16) == len(pair) == 2
            and {ep[0] for ep in pair} == {False, True}
            and all(attr == 2 and packet in packets for _, attr, packet, _ in pair))


@dataclass
class Port:
    name: str
    speed: str
    kind: str
    detail: str
    target: bool = False

    @property
    def probed(self):
        # xhci.poll_ports only resets direct low/full/high-speed ports.
        return '.' not in self.name and self.speed in ('1.5', '12', '480')

    def describe(self):
        place = 'via hub' if '.' in self.name else 'direct'
        tag = ' (requested)' if self.target else ''
        note = 'ignored by guest' if not self.probed else self.detail
        suffix = f' - {note}' if note else ''
        return f'  {self.name}  {self.speed} Mb/s  {place}  {self.kind}{tag}{suffix}'


def inspect_device(device, disks, target):
    speed = (device / 'speed').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', speed):
        raise ValueError
    interfaces = list(device.glob(device.name + ':*'))
    if not interfaces or len(interfaces) != number(device / 'bNumInterfaces'):
        raise ValueError
    boot = []
    for interface in interfaces:
        codes = tuple(number(interface / field, 16) for field in
                      ('bInterfaceClass', 'bInterfaceSubClass', 'bInterfaceProtocol'))
        alternate = number(interface / 'bAlternateSetting')
        if codes[0] == 9:
            return Port(device.name, speed, 'hub', 'downstream ports unsupported')
        if codes[0] == 8:
            nodes = [node for node in disks if device in node.parents]
            bot = (len(interfaces) == 1 and codes == (8, 6, 0x50) and alternate == 0
                   and speed in ('12', '480') and storage(interface, speed))
            issue = disk_problem(nodes) if bot else 'requires a single USB 2 SCSI/BOT interface'
            return Port(device.name, speed, 'BOT disk' if bot else 'mass storage', issue,
                        any(node.name == target for node in nodes))
        if codes == (3, 1, 1) and alternate == 0:
            boot.append(interface)
    if boot:
        issue = '' if any(map(keyboard, boot)) else 'missing boot interrupt endpoint'
        return Port(device.name, speed, 'boot keyboard', issue)
    return None


def inventory(root, target):
    # PCI domain zero, then bus/device/function order, as in jihoo_pci_find_xhci.
    controllers = [p.resolve(strict=True) for p in sorted((root / 'bus/pci/devices').iterdir())
                   if re.fullmatch(r'0000:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]', p.name)
                   and number(p / 'class', 16) == 0x0c0330]
    disks = [p.resolve(strict=True) for p in (root / 'class/block').iterdir()
             if re.fullmatch('sd[a-z]+', p.name)]
    if target and not any(p.name == target for p in disks):
        raise ValueError
    ports = {controller: [] for controller in controllers}
    for link in sorted((root / 'bus/usb/devices').iterdir()):
        if not re.fullmatch(r'[0-9]+-[0-9]+(?:\.[0-9]+)*', link.name):
            continue
        device = link.resolve(strict=True)
        if device.name != link.name:
            raise ValueError
        port = inspect_device(device, disks, target)
        if port:
            controller = next((p for p in device.parents if p in ports), None)
            ports.setdefault(controller, []).append(port)
    return controllers, ports


def problems(ports, target):
    visible = [p for p in ports if p.probed]
    if not any(p.kind == 'boot keyboard' and not p.detail for p in visible):
        yield 'Connect a boot keyboard directly to this controller.'
    storage = [p for p in visible if p.kind in ('BOT disk', 'mass storage')]
    if not storage:
        yield 'Connect the workspace disk directly at USB 2 speed on this controller.'
    elif len(storage) > 1:
        yield 'Multiple direct USB 2 storage devices. Leave only the workspace disk connected.'
    elif target and not storage[0].target:
        yield 'The requested disk is not on this controller at a direct USB 2 port.'
    elif storage[0].detail:
        yield 'The connected storage device does not meet workspace requirements.'


def main(argv=None, root=Path('/sys'), dev=Path('/dev')):
    parser = Parser(prog='usb-ports.py', description=__doc__, allow_abbrev=False)
    parser.add_argument('--controller', type=int, default=0, metavar='N', help='xHCI index (default 0)')
    parser.add_argument('disk', nargs='?', type=Path, help='whole /dev/sdX or /dev/disk/by-id/usb-... link')
    args = parser.parse_args(argv)
    if args.controller < 0:
        parser.error('invalid controller')
    try:
        target = disk_name(args.disk, dev) if args.disk else None
        controllers, ports = inventory(root, target)
    except (OSError, RuntimeError, ValueError):
        print('Check the whole-disk path and Linux sysfs access, then retry.', file=sys.stderr)
        return 2
    index = args.controller
    issues = ['No such domain 0000 xHCI controller.']
    matches = []
    for i, controller in enumerate(controllers):
        selected = '  (selected)' if i == index else ''
        empty = '' if ports[controller] else '  no matching devices'
        print(f'xHCI #{i}  {controller.name}{selected}{empty}')
        for port in ports[controller]:
            print(port.describe())
        reasons = list(problems(ports[controller], target))
        if i == index:
            issues = reasons
        elif not reasons:
            matches.append(i)
    if None in ports:
        print('Outside domain 0000 xHCI controllers')
        for port in ports[None]:
            print(port.describe())
    print(f'Workspace 3  {"BLOCKED" if issues else "PASS"} on xHCI #{index}')
    for issue in issues:
        print('  ' + issue)
    if issues and matches:
        print(f'  This placement matches --controller {matches[0]}.')
    print('Active Linux USB interfaces only. Firmware boot and disk contents are untested.')
    return 1 if issues else 0


if __name__ == '__main__':
    sys.exit(main())

"""Generate the boot mode's embedded program table for host or guest assembly."""
from pathlib import Path
import json
import os
import sys

if len(sys.argv) != 4:
    raise SystemExit('Usage: kernel-probe.py OUTPUT.S MODE USER_DIRECTORY')
output, mode, user = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
xhci_index = int(os.environ.get('KAGUYA_XHCI_INDEX', '0'))
if not 0 <= xhci_index <= 65535:
    raise SystemExit('KAGUYA_XHCI_INDEX must be in 0..65535')
image = user / 'verify.kef'
data = '.incbin ' + json.dumps(str(image)) + '\n' if mode in ('ring3-test', 'filesystem-test', 'scheduler-test', 'shell', 'nvme-shell', 'hardware-shell') else ''
output.write_text('''
.text
.globl jihoo_probe_data
jihoo_probe_data:
    leaq probe_start(%rip), %rax
    ret
.globl jihoo_probe_size
jihoo_probe_size:
    leaq probe_end(%rip), %rax
    leaq probe_start(%rip), %rcx
    subq %rcx, %rax
    ret
.section .rdata,"dr"
probe_start:
''' + data + 'probe_end:\n')
names = {
    'shell': ['init', 'ls', 'cat', 'write', 'rm', 'ping', 'wget'],
    'hardware-shell': ['init', 'ls', 'cat', 'write', 'rm'],
    'usb-workspace': ['init', 'ls', 'cat', 'write', 'rm', 'edit'],
}.get(mode, [])
with output.open('a') as source:
    source.write(f'.text\n.globl jihoo_xhci_index\njihoo_xhci_index:\n    movq ${xhci_index}, %rax\n    ret\n')
    source.write('''
.text
.globl jihoo_program_count
jihoo_program_count:
    movq $%d, %%rax
    ret
.globl jihoo_program_table
jihoo_program_table:
    leaq program_table(%%rip), %%rax
    ret
.section .rdata,"dr"
.p2align 3
program_table:
''' % len(names))
    for name in names:
        source.write(f'.quad name_{name}, {len(name)+4}, data_{name}, end_{name}-data_{name}\n')
    for name in names:
        source.write(f'name_{name}:\n.asciz "{name}.kef"\ndata_{name}:\n.incbin ' + json.dumps(str(user / f'{name}.kef')) + f'\nend_{name}:\n')

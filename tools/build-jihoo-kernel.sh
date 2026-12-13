#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-hardware-test}"
case "$mode" in
    hardware-test) entry=boot ;;
    cpu-test) entry=cpu_test ;;
    ring3-test) entry=ring3_test ;;
    filesystem-test) entry=filesystem_test ;;
    scheduler-test) entry=scheduler_test ;;
    shell) entry=shell ;;
    nvme-shell) entry=nvme_shell ;;
    hardware-shell) entry=hardware_shell ;;
    usb-workspace) entry=usb_workspace ;;
    *) echo 'Build mode must be hardware-test, cpu-test, ring3-test, filesystem-test, scheduler-test, shell, hardware-shell, usb-workspace or nvme-shell' >&2; exit 2 ;;
esac
source tools/jihoo-env.sh
net=none
display=gop
if [[ "$mode" == nvme-shell ]]; then
    # The resolver emits data, never a shell fragment. Other boots stay isolated.
    if ! plan="$(./jogak resolve)"; then
        printf '%s\n' "$plan" >&2
        exit 1
    fi
    mapfile -t selection <<< "$plan"
    net="${selection[0]#net=}"
    display="${selection[1]#display=}"
    printf 'Jogak: net=%s display=%s\n' "$net" "$display"
fi
output="$PWD/target/jihoo-kernel/$mode"
mkdir -p "$output/esp/EFI/BOOT"
compiler="${CC:-clang}"
if [[ "$mode" == shell || "$mode" == nvme-shell || "$mode" == hardware-shell || "$mode" == usb-workspace ]]; then
    JIHOO_BIN="$JIHOO_BIN" KAGUYA_USER_OUTPUT="$output/user" bash user/build-jihoo.sh verify init ls cat write rm ping wget edit
elif [[ "$mode" == ring3-test || "$mode" == filesystem-test || "$mode" == scheduler-test ]]; then
    JIHOO_BIN="$JIHOO_BIN" KAGUYA_USER_OUTPUT="$output/user" bash user/build-jihoo.sh verify
fi
python3 - "$output" "$mode" <<'PY'
from pathlib import Path
import json
import os
import sys
output = Path(sys.argv[1])
xhci_index = int(os.environ.get('KAGUYA_XHCI_INDEX', '0'))
if not 0 <= xhci_index <= 65535:
    raise SystemExit('KAGUYA_XHCI_INDEX must be in 0..65535')
image = output / 'user/verify.kef'
data = '.incbin ' + json.dumps(str(image)) + '\n' if sys.argv[2] in ('ring3-test', 'filesystem-test', 'scheduler-test', 'shell', 'nvme-shell', 'hardware-shell') else ''
(output / 'probe.S').write_text('''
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
names = ['init', 'ls', 'cat', 'write', 'rm', 'ping', 'wget'] if sys.argv[2] == 'shell' else (['init', 'ls', 'cat', 'write', 'rm'] if sys.argv[2] == 'hardware-shell' else [])
if sys.argv[2] == 'usb-workspace':
    names = ['init', 'ls', 'cat', 'write', 'rm', 'edit']
with (output / 'probe.S').open('a') as source:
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
        source.write(f'name_{name}:\n.asciz "{name}.kef"\ndata_{name}:\n.incbin ' + json.dumps(str(output / f'user/{name}.kef')) + f'\nend_{name}:\n')
PY
"$compiler" -target x86_64-unknown-windows -ffreestanding -fno-pic \
    -c "$output/probe.S" -o "$output/probe.obj"
for source in arch standalone/entry standalone/cpu standalone/task standalone/ap; do
    name="${source##*/}"
    "$compiler" -target x86_64-unknown-windows -ffreestanding -fno-pic \
        -c "src/jihoo/$source.S" -o "$output/$name.obj"
done
"$JIHOO_BIN" build -O2 -mno-red-zone -mgeneral-regs-only \
    -I "drivers/net/$net" -I "drivers/display/$display" -I src/jihoo/runtime -I src/jihoo \
    "src/jihoo/standalone/$entry.jh" "$output/arch.obj" "$output/entry.obj" "$output/cpu.obj" "$output/task.obj" "$output/ap.obj" "$output/probe.obj" -o "$output/os.efi"
cp "$output/os.efi" "$output/esp/EFI/BOOT/BOOTX64.EFI"
printf 'net=%s\ndisplay=%s\n' "$net" "$display" > "$output/jogak.profile"
printf 'Standalone jihoo EFI: %s/os.efi\n' "$output"

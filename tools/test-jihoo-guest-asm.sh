#!/usr/bin/env bash
# Compare the in-guest assembler against the host toolchain, including relocations.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
mkdir -p target/asm-qa
work="$(mktemp -d "$PWD/target/asm-qa/test.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
mkdir "$work/host" "$work/guest"

clang="${CLANG:-clang}"
compiler="${JIHOO_SOURCE:-../jihoo2}/compiler"
export JIHOO_BACKEND=tinyasm
JIHOO_LINKER=tinyasm JIHOO_ELF_BASE=0x400000000000 "$JIHOO_BIN" build \
    --no-cache --freestanding --release -I "$compiler" tools/guest-asm/main.jh -o "$work/kas"

programs=(verify init ls cat write rm ping wget edit rebuild)
CC="$clang" KAGUYA_USER_OUTPUT="$work/host" bash user/build-jihoo.sh "${programs[@]}"
"$work/kas" user/jihoo/runtime.S "$work/guest/runtime.o"
for program in "${programs[@]}"; do
    "$JIHOO_BIN" build --target kaguya "user/jihoo/$program.jh" "$work/guest/runtime.o" \
        -o "$work/guest/$program.kef"
    cmp "$work/host/$program.kef" "$work/guest/$program.kef"
done

assemble_pair() {
    "$clang" -target x86_64-unknown-windows -ffreestanding -fno-pic \
        -c "$1" -o "$work/host/$2.obj"
    "$work/kas" "$1" "$work/guest/$2.obj"
}

assemble_pair src/jihoo/arch.S arch
for name in entry cpu task ap; do
    assemble_pair "src/jihoo/standalone/$name.S" "$name"
done
for entry in nvme_shell system_shell shell; do
    mode=nvme-shell
    if [[ "$entry" == shell ]]; then mode=shell; fi
    KAGUYA_XHCI_INDEX=7 python3 tools/kernel-probe.py "$work/probe.S" "$mode" "$work/guest"
    assemble_pair "$work/probe.S" "$entry"
    for dir in "$work/host" "$work/guest"; do
        JIHOO_LINKER=tinyasm "$JIHOO_BIN" build -O2 -mno-red-zone -mgeneral-regs-only \
            -I drivers/net/e1000 -I drivers/display/virtio-gpu -I src/jihoo/runtime -I src/jihoo \
            "src/jihoo/standalone/$entry.jh" "$dir"/{arch,entry,cpu,task,ap}.obj \
            "$dir/$entry.obj" -o "$dir/$entry.efi"
    done
    cmp "$work/host/$entry.efi" "$work/guest/$entry.efi"
done

# Widening the second jump also pushes the first one past rel8 range.
cat >"$work/operands.S" <<'ASM'
.text
.macro LOAD n, skip=0
    .if !\skip
    pushq $\n
    .endif
    movl $\n, %r13d
.endm
.globl example
example:
    LOAD 127
    LOAD 128, 1
    movq $-0x1000, %r11
    movq %r10, -129(%r13,%r12,4)
    movq 127(%r13,%r12,2), %rsi
    movb %sil, %gs:56
    movw %r9w, %r10w
    jz 1f
    jmp 2f
    .quad 0,0,0,0,0,0,0,0,0,0,0,0,0,0,0
    .long 0
1:
    .quad 0
2:
    ret
ASM
assemble_pair "$work/operands.S" operands

python3 - "$work" <<'PY'
from pathlib import Path
import struct
import subprocess
import sys

root = Path(sys.argv[1])


def runtime_text(path):
    obj = path.read_bytes()
    table, = struct.unpack_from('<Q', obj, 40)
    stride, count, names = struct.unpack_from('<HHH', obj, 58)
    strings, = struct.unpack_from('<Q', obj, table + stride * names + 24)
    for i in range(count):
        name, offset, size = struct.unpack_from('<I20xQQ', obj, table + i * stride)
        if obj.startswith(b'.text\0', strings + name):
            return obj[offset:offset + size]
    raise SystemExit(f'{path} lacks .text')


def sections(path):
    obj = path.read_bytes()
    count, = struct.unpack_from('<H', obj, 2)
    out = {}
    for i in range(count):
        name, size, offset, flags = struct.unpack_from('<8s8xII12xI', obj, 20 + i * 40)
        name = name.rstrip(b'\0')
        if size:
            out[name] = flags, size, obj[offset:offset + size] if offset else b''
    return out


if runtime_text(root / 'guest/runtime.o') != runtime_text(root / 'host/.jihoo/runtime.o'):
    raise SystemExit('runtime.o code differs from Clang')
for obj in sorted((root / 'guest').glob('*.obj')):
    if sections(obj) != sections(root / 'host' / obj.name):
        raise SystemExit(f'{obj.name} section contents or flags differ from Clang')

src = root / 'bad.S'
dst = root / 'bad.obj'
dst.write_bytes(b'unchanged')
for text in (
    'unknown %rdi, %rax', 'movq $2147483648, %rax', 'movb %r8w, %al', 'call *%eax',
    'movq 0(%rax,%rsp,1), %rdx', 'movq (%rax,%rbx,3), %rsi', 'lock cmpxchgq %r8, %rax',
    'jmp 1f', 'a:\na:', '.word 65536', '.bss\n.quad 1', '#include "unsupported"',
    '.section .rdata,"dr"\n.incbin "missing.bin"',
    '.section .rdata,"dr"\nstart:\n.long 1\n.org start+1',
    '.section .rdata,"dr"\n.quad nonexistent-foo',
    '.macro A n\n#if(0)\nret\n#endif\n.endm\nA 2',
    '.macro A n\n.if !\\n\nret\n.endm\nA 2',
):
    src.write_text(text + '\n')
    result = subprocess.run([root / 'kas', src, dst], cwd=root, capture_output=True)
    if result.returncode != 1 or b'bad.S:' not in result.stderr or dst.read_bytes() != b'unchanged':
        raise SystemExit(f'expected a diagnostic and preserved output for {text!r}')
PY
echo 'Guest assembly matches Clang sections, ten linked KEFs and three linked EFI images.'

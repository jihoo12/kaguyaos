#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

output="${KAGUYA_USER_OUTPUT:-$PWD/target/jihoo-user}"
mkdir -p "$output"

source tools/jihoo-env.sh
linker="${JIHOO_LD:-ld.lld}"
compiler="${CC:-clang}"
build_dir="$output/.jihoo"
mkdir -p "$build_dir"
"$compiler" -c -ffreestanding user/jihoo/runtime.S -o "$build_dir/runtime.o"

for program in "$@"; do
    printf 'Compiling user/jihoo/%s.jh -> %s/%s.kef...\n' "$program" "$output" "$program"
    "$JIHOO_BIN" emit-obj --lib -O2 -mno-red-zone -mgeneral-regs-only \
        "user/jihoo/$program.jh" -o "$build_dir/$program.o"
    "$linker" -T user/linker.ld --oformat=binary --apply-dynamic-relocs \
        -o "$output/$program.kef" "$build_dir/runtime.o" "$build_dir/$program.o"
done

# A raw binary omits alignment before .bss. Catch an invalid stored length
# here, while the failing executable is known, before booting the image.
python3 - "$output" "$@" <<'PY'
from pathlib import Path
import struct
import sys

for program in sys.argv[2:]:
    path = Path(sys.argv[1]) / f'{program}.kef'
    size = path.stat().st_size
    with path.open('rb') as source:
        magic, entry, start, memory, stored = struct.unpack('<4sIIII', source.read(20))
    if (magic != b'KEF\x01' or start != 32 or not entry < stored <= memory
            or start + stored != size):
        raise SystemExit(f'{path}: invalid KEF layout (entry={entry}, image={memory}, '
                         f'stored={stored}, offset={start}, file={size})')
PY

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# != 1 || ! -f "$1" ]]; then
    echo 'Usage: bash tools/prepare-linux-test.sh PREPARED_TEST_IMAGE' >&2
    exit 2
fi
source tools/jihoo-env.sh
output="$PWD/target/jihoo-linux-test"
mkdir -p "$output"
tool="$PWD/target/jihoo-tools/kef-tool"
bash tools/build-kef-tool.sh
"$tool" check "$1"
"$JIHOO_BIN" build --freestanding -O2 tools/linux-probe.jh -o "$output/linux-probe"
"$tool" insert-linux "$1" "$output/linux-probe" linux-probe
# Failed preflight must leave the installed executable intact.
printf '\177ELFbroken' > "$output/broken"
if "$tool" insert-linux "$1" "$output/broken" linux-probe > "$output/error.log" 2>&1; then
    echo 'Accepted a truncated ELF' >&2
    exit 1
fi
grep -q 'invalid ELF header' "$output/error.log"
python3 - "$output" <<'PY'
from pathlib import Path
import struct
import sys
out = Path(sys.argv[1])
image = bytearray((out / 'linux-probe').read_bytes())
phoff, = struct.unpack_from('<Q', image, 32)
struct.pack_into('<I', image, phoff, 3)  # PT_INTERP
(out / 'interpreter').write_bytes(image)
PY
if "$tool" insert-linux "$1" "$output/interpreter" linux-probe > "$output/error.log" 2>&1; then
    echo 'Accepted an ELF requiring an interpreter' >&2
    exit 1
fi
grep -q 'ELF needs a dynamic linker' "$output/error.log"
"$tool" extract "$1" linux-probe "$output/readback"
cmp "$output/linux-probe" "$output/readback"
"$tool" insert "$1" "$output/broken" qa-broken
"$tool" insert "$1" "$output/interpreter" qa-dynamic

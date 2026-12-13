#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# > 1 )) || [[ ! "${1:-524288}" =~ ^[1-9][0-9]*$ ]]; then
    echo 'Usage: tools/build-usb-workspace.sh [NUMBER_OF_512_BYTE_SECTORS]' >&2
    exit 2
fi
sectors="${1:-524288}"
source tools/jihoo-env.sh
if [[ "${KAGUYA_JIHOO:-}" == system ]]; then
    echo 'The system profile requires a separate NVMe image. Use KAGUYA_JIHOO=selfhost for USB.' >&2
    exit 2
fi
for tool in mformat mmd mcopy mtype sfdisk; do
    command -v "$tool" >/dev/null || { echo "Missing $tool (install mtools and util-linux)" >&2; exit 2; }
done
output="$PWD/target/usb-workspace"
if [[ "${KAGUYA_JIHOO:-}" == selfhost ]]; then output="$PWD/target/selfhost"; fi
mkdir -p "$output"
scratch="$(mktemp -d "$output/.build-XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
bash tools/build-usb-menu.sh
bash tools/build-hardware-test.sh
bash tools/build-hardware-shell.sh
bash tools/build-jihoo-kernel.sh usb-workspace
bash tools/build-kef-tool.sh
tool=target/jihoo-tools/kef-tool
data="$scratch/data.img"
# Initialize only a new regular file in the private build directory.
python3 - "$data" <<'PY'
import sys
with open(sys.argv[1], 'xb') as output:
    output.truncate(65 * 1024 * 1024)
PY
"$tool" format "$data"
for name in init ls cat write rm edit; do
    "$tool" insert "$data" "target/jihoo-kernel/usb-workspace/user/$name.kef" "$name.kef"
done
"$tool" mkdir "$data" work
"$tool" insert "$data" examples/usb-welcome.txt welcome.txt
if [[ "${KAGUYA_JIHOO:-1}" == 1 || "${KAGUYA_JIHOO:-1}" == selfhost ]]; then
    bash tools/install-jihoo.sh "$data"
    "$tool" insert "$data" examples/hello.jh work/main.jh
fi
if [[ -n "${KAGUYA_BUSYBOX:-}" ]]; then
    "$tool" insert-linux "$data" "$KAGUYA_BUSYBOX" busybox
fi
python3 tools/usb-image.py "$scratch" "$sectors"
"$tool" check-usb "$scratch/kaguya-usb.img"
if [[ -L "$output/kaguya-usb.img" || ( -e "$output/kaguya-usb.img" && ! -f "$output/kaguya-usb.img" ) ]]; then
    echo "Expected a regular output image" >&2
    exit 1
fi
mv -fT "$scratch/kaguya-usb.img" "$output/kaguya-usb.img"
printf 'Fresh USB image: %s/kaguya-usb.img (%s sectors). No device was written.\n' "$output" "$sectors"

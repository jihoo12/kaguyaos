#!/usr/bin/env bash
# Install the adjacent compiler as an ordinary static Linux executable.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
if (( $# > 1 )); then
    echo 'Usage: bash tools/install-jihoo.sh [PREPARED_IMAGE]' >&2
    exit 2
fi
image="${1:-${KAGUYA_DISK_IMAGE:-nvme.img}}"
source_dir="${JIHOO_SOURCE:-../jihoo2}"
if [[ ! -f "$image" || ! -f "$source_dir/compiler/main.jh" || ! -f "$source_dir/lib/std/prelude.jh" ]]; then
    echo 'Need a prepared regular disk image and a Jihoo 2 checkout. Set JIHOO_SOURCE to select the checkout.' >&2
    exit 1
fi
bash tools/build-kef-tool.sh
tool=target/jihoo-tools/kef-tool
"$tool" check "$image"
mkdir -p target/guest-jihoo
# Keep the compiler away from low firmware mappings, even when it grows.
JIHOO_BACKEND=tinyasm "$JIHOO_BIN" emit-obj --freestanding --release \
    -I "$source_dir/lib" "$source_dir/compiler/main.jh" -o target/guest-jihoo/jihoo.o
"$JIHOO_LD" -m elf_x86_64 -static --gc-sections -e _start --image-base=0x400000000000 \
    target/guest-jihoo/jihoo.o -o target/guest-jihoo/jihoo
"$tool" insert-linux "$image" target/guest-jihoo/jihoo jihoo
"$tool" mkdir "$image" /lib
for package in std jihoo; do
    "$tool" mkdir "$image" "/lib/$package"
    for file in "$source_dir/lib/$package/"*.jh; do
        name="${file##*/}"
        case "$name" in
            *.uefi.jh|*.wasm32.jh|*.aarch64.jh|os_thread.jh) continue ;;
            # The Linux variant exceeds KAGFAT16's 21-byte file name limit.
            # The loader falls back to the unsuffixed module name.
            os_thread.freestanding.jh) name=os_thread.jh ;;
        esac
        "$tool" insert "$image" "$file" "/lib/$package/$name"
    done
done
"$tool" insert "$image" "$source_dir/LICENSE" /lib/LICENSE
"$tool" insert "$image" examples/hello.jh /lib/hello.jh
if [[ "${KAGUYA_JIHOO:-}" == selfhost ]]; then
    # Preserve module paths, including the compiler's tinyasm backend.
    shopt -s globstar nullglob
    for dir in "$source_dir"/compiler/**/; do
        dest="${dir#"$source_dir"/}"
        "$tool" mkdir "$image" "${dest%/}"
        for file in "$dir"*.jh; do
            "$tool" insert "$image" "$file" "$dest${file##*/}"
        done
    done
    "$tool" insert "$image" examples/compare.jh /lib/compare.jh
fi
echo "Installed the Jihoo compiler and library in $image"

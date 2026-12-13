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
if [[ "${KAGUYA_JIHOO:-}" == system ]]; then
    "$tool" check-large "$image"
else
    "$tool" check "$image"
fi
mkdir -p target/guest-jihoo
"${CC:-clang}" -c -ffreestanding user/jihoo/runtime.S -o target/guest-jihoo/runtime.o
# Use the same linker, address and release settings as a rebuild in the guest.
JIHOO_BACKEND=tinyasm JIHOO_LINKER=tinyasm JIHOO_ELF_BASE=0x400000000000 \
    "$JIHOO_BIN" build --no-cache --freestanding --release \
    -I "$source_dir/lib" "$source_dir/compiler/main.jh" -o target/guest-jihoo/jihoo
"$tool" insert-linux "$image" target/guest-jihoo/jihoo jihoo
"$tool" mkdir "$image" /lib
for package in std jihoo; do
    "$tool" mkdir "$image" "/lib/$package"
    for file in "$source_dir/lib/$package/"*.jh; do
        name="${file##*/}"
        case "$name" in
            *.uefi.jh) if [[ "${KAGUYA_JIHOO:-}" != system ]]; then continue; fi ;;
            *.wasm32.jh|*.aarch64.jh|os_thread.jh) continue ;;
            # The Linux variant exceeds KAGFAT16's 21-byte file name limit.
            # The loader falls back to the unsuffixed module name.
            os_thread.freestanding.jh) name=os_thread.jh ;;
        esac
        "$tool" insert "$image" "$file" "/lib/$package/$name"
    done
done
"$tool" insert "$image" "$source_dir/LICENSE" /lib/LICENSE
"$tool" insert "$image" examples/hello.jh /lib/hello.jh
"$tool" insert "$image" user/jihoo/kaguya.jh /lib/kaguya.jh
"$tool" insert "$image" target/guest-jihoo/runtime.o /lib/runtime.o
"$tool" insert "$image" examples/native.jh /lib/native.jh
if [[ "${KAGUYA_JIHOO:-}" == selfhost || "${KAGUYA_JIHOO:-}" == system ]]; then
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
    "$tool" mkdir "$image" /user
    for file in user/jihoo/*.jh user/jihoo/runtime.S; do
        "$tool" insert "$image" "$file" "/user/${file##*/}"
    done
    JIHOO_PATH="$source_dir/lib" target/guest-jihoo/jihoo build --no-cache --target kaguya \
        user/jihoo/rebuild.jh target/guest-jihoo/runtime.o -o target/guest-jihoo/rebuild.kef
    "$tool" insert "$image" target/guest-jihoo/rebuild.kef /rebuild.kef
fi
if [[ "${KAGUYA_JIHOO:-}" == system ]]; then
    bash tools/install-system.sh "$image"
fi
echo "Installed the Jihoo compiler and library in $image"

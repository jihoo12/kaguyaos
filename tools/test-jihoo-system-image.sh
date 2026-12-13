#!/usr/bin/env bash
# Exercise the actual installer without exposing an existing user disk.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
mkdir -p target
work="$(mktemp -d "$PWD/target/system-image-test.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
export KAGUYA_JIHOO=system KAGUYA_DISK_IMAGE="$work/dev.img" KAGUYA_USER_OUTPUT="$work"
export JIHOO_SOURCE="$work/missing-compiler"
unset KAGUYA_BUSYBOX
for program in init ls cat write rm ping wget edit; do
    printf '%s\n' "$program" > "$work/$program.kef"
done
expect_failure() {
    local message=$1
    shift
    if "$@" >"$work/result" 2>&1 || ! grep -Fq "$message" "$work/result"; then
        cat "$work/result" >&2
        echo "Expected failure containing $message" >&2
        exit 1
    fi
}
expect_failure 'a Jihoo 2 checkout' bash user/insert.sh
[[ ! -e "$KAGUYA_DISK_IMAGE" ]]
expect_failure 'Missing' bash run.sh --prepared-system
expect_failure 'requires a separate NVMe image' bash tools/build-usb-workspace.sh
printf 'unrecognized\n' > "$KAGUYA_DISK_IMAGE"
truncate -s 4M "$KAGUYA_DISK_IMAGE"
cp "$KAGUYA_DISK_IMAGE" "$work/before"
expect_failure 'unrecognized' bash user/insert.sh
cmp "$KAGUYA_DISK_IMAGE" "$work/before"
target/jihoo-tools/kef-tool format "$KAGUYA_DISK_IMAGE"
cp "$KAGUYA_DISK_IMAGE" "$work/before"
expect_failure 'expected a large KAGFAT16 image' bash user/insert.sh
cmp "$KAGUYA_DISK_IMAGE" "$work/before"
echo 'System installer preserved unknown and legacy images and discarded a failed first install.'

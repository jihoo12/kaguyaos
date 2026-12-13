#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
image="${KAGUYA_DISK_IMAGE:-nvme.img}"
output="${KAGUYA_USER_OUTPUT:-$PWD/target/jihoo-user}"
for program in init ls cat write rm ping wget edit; do
    if [[ ! -f "$output/$program.kef" ]]; then
        echo "Missing $output/$program.kef; run ./user/build.sh first" >&2
        exit 1
    fi
done
bash tools/prepare-image.sh "$image"
for program in init ls cat write rm ping wget edit; do
    target/jihoo-tools/kef-tool insert "$image" "$output/$program.kef" "$program.kef"
done
if [[ -n "${KAGUYA_BUSYBOX:-}" ]]; then
    target/jihoo-tools/kef-tool insert-linux "$image" "$KAGUYA_BUSYBOX" busybox
fi
if [[ "${KAGUYA_JIHOO:-0}" == 1 || "${KAGUYA_JIHOO:-0}" == selfhost ]]; then
    bash tools/install-jihoo.sh "$image"
fi
printf 'All programs inserted into %s\n' "$image"

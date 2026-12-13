#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "${1:-}" == --prepared-system || "${KAGUYA_JIHOO:-}" == system ]]; then
    if [[ "${1:-}" == --prepared-system ]]; then
        shift
    else
        bash tools/prepare-system.sh
    fi
    image="${KAGUYA_DISK_IMAGE:-target/system/nvme.img}"
    profile_file=target/system/jogak.profile
    esp=target/system/esp
    for file in "$image" "$profile_file" "$esp/EFI/BOOT/BOOTX64.EFI" "$esp/EFI/KAGUYA/SEED.EFI"; do
        if [[ ! -f "$file" ]]; then
            echo "Missing $file. Prepare the system with ./tools/prepare-system.sh" >&2
            exit 1
        fi
    done
    memory="${KAGUYA_MEMORY:-1024}"
    reboot_args=()
else
    source tools/jihoo-env.sh
    bash build.sh
    image="${KAGUYA_DISK_IMAGE:-nvme.img}"
    if [[ ! -e "$image" ]]; then
        KAGUYA_USER_OUTPUT="$PWD/target/jihoo-kernel/nvme-shell/user" bash user/insert.sh
    fi
    profile_file=target/kaguya/jogak.profile
    esp=esp
    memory="${KAGUYA_MEMORY:-256}"
    reboot_args=(-no-reboot)
fi

mapfile -t profile < "$profile_file"
case "${profile[0]}" in
    net=e1000)
        netdev=user,id=net0
        if [[ -n "${KAGUYA_HOSTFWD:-}" ]]; then
            netdev+=",hostfwd=$KAGUYA_HOSTFWD"
        fi
        net_args=(-device e1000,netdev=net0 -netdev "$netdev")
        ;;
    net=none) net_args=(-nic none) ;;
    *) echo "Unsupported QEMU network provider: ${profile[0]}" >&2; exit 1 ;;
esac
gpu_args=(-vga none -device virtio-vga)
if [[ "${GPU:-${profile[1]#display=}}" == gop ]]; then
    gpu_args=(-vga std)
fi
trace_args=()
if [[ "${KAGUYA_TRACE:-0}" == 1 ]]; then
    trace_args=(-d int,cpu_reset -D qemu.log)
fi
# Keep the boot directory read-only. Firmware writes go to a temporary
# overlay while the NVMe disk remains persistent unless -snapshot is passed.
exec qemu-system-x86_64 \
    -cpu "${KAGUYA_CPU:-qemu64,+rdrand}" \
    -smp "${KAGUYA_CPUS:-2}" \
    -m "$memory" \
    "${gpu_args[@]}" \
    -bios "${OVMF_BIOS}" \
    -drive "format=raw,file=fat:ro:$esp,snapshot=on" \
    -drive "file=${image//,/,,},if=none,id=nvm,format=raw" \
    -device nvme,serial=deadbeef,drive=nvm \
    -device qemu-xhci,id=xhci,msi=off,msix=off \
    -device usb-kbd,bus=xhci.0 \
    "${net_args[@]}" \
    -serial "${KAGUYA_SERIAL:-stdio}" \
    "${trace_args[@]}" \
    "${reboot_args[@]}" \
    "$@"

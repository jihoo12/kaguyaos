# Hardware bring-up

The [normal QEMU build](../../README.md#build-and-run) starts NVMe, networking and multiple CPUs. The following images limit which parts of the machine kaguyaOS can touch. All three have been tested in QEMU. Physical boot validation of the Jihoo builds is still pending.

## 1. Check the firmware handoff

Start with this diagnostic image. Run the commands from the repository root.

```sh
./tools/build-hardware-test.sh
python3 tools/gpu-smoke.py --hardware-test
```

Use only `target/hardware-test/esp/EFI/BOOT/BOOTX64.EFI` for the first hardware boot. It reports GOP and memory map information, leaves UEFI boot services, checks kernel allocation and cleanup, then halts at `HARDWARE TEST READY`. Device initialization, replacement page tables, timers, secondary CPUs and userspace remain off.

## 2. Try the diskless shell

After the diagnostic succeeds, build the second image separately.

```sh
./tools/build-hardware-shell.sh
python3 tools/gpu-smoke.py --hardware-shell --shell-io --shutdown
python3 tools/gpu-smoke.py --hardware-shell --resolution 2560x1440
python3 tools/gpu-smoke.py --hardware-shell --usb-mouse --keyboard-stress
python3 tools/gpu-smoke.py --hardware-shell --no-keyboard
```

This image is `target/hardware-shell/esp/EFI/BOOT/BOOTX64.EFI`. It sets up CPU tables, paging and a cooperative scheduler on the boot CPU. The shell and four file utilities (`ls`, `cat`, `write` and `rm`) run in ring 3. Only a fresh 8 MiB RAM filesystem is initialized. Files disappear at reboot or shutdown. Physical storage, networking, timers and secondary CPUs stay off.

Connect a boot-protocol USB keyboard directly before boot. The shell polls one xHCI controller with external interrupts disabled, which can keep one CPU busy. To select controller 1, run `KAGUYA_XHCI_INDEX=1 ./tools/build-hardware-shell.sh`. Enumeration stops at the first usable keyboard. Hubs, hotplug, NKRO-only keyboards and endpoint recovery are unsupported.

For either milestone, copy the selected EFI file to `EFI/BOOT/BOOTX64.EFI` on a prepared FAT32 UEFI USB drive. The firmware must allow an unsigned image. The build scripts leave physical USB drives untouched.

## 3. Work from USB

The [USB workspace guide](usb-workspace.md) covers building, testing, installing and extracting files. Its UEFI menu can also launch the two isolated images above from the same drive. Only option 3 enables the USB storage driver. Choose it after checking the diagnostic and keyboard. Keep the flash drive connected through `shutdown`.

## September 2026 hardware photos

These photos show the earlier Rust implementation running on physical hardware at 2560×1440. They predate the current Jihoo kernel.

- September 27 — [Firmware diagnostics](20260927_141243.jpg), [first diskless prompt](20260927_143239.jpg) and [shell help](20260927_181627.jpg)
- September 28 — [Writing and reading a file on the RAM disk](20260928_194141.jpg)

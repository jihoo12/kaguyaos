# Jihoo kernel

Build the UEFI kernel with Jihoo 2 and assembly.

```sh
./build.sh
```

The public artifact is `target/kaguya/os.efi`; `esp/EFI/BOOT/BOOTX64.EFI` is the boot copy. The compiler is selected through `JIHOO_BIN`, `../jihoo2/out/dev-jihoo` or PATH. See the [root README](../../README.md) for prerequisites, disk preparation and QEMU commands.

`standalone/platform.jh` owns the firmware handoff and initialization. Its normal path connects owned collections, memory/page tables, per-CPU interrupt/syscall entry, ACPI/APIC/SMP, task queues, file tables, NVMe/KAGFAT16, xHCI keyboard input, display/virtio-gpu and E1000/IPv4/UDP/DNS/TCP. Jogak selects the `net_link` and `scanout` modules from [drivers](../../drivers/). Isolated boot modes select the offline network link and GOP unconditionally.

The [system development profile](../../docs/selfhosting.md) builds `standalone/system_shell.jh` inside the guest. It uses the same NVMe boot path and tries `/build/init.kef` on a large development volume. The seed entry `standalone/nvme_shell.jh` always starts the original shell. `fat_check.jh` checks the metadata of USB workspaces and large development volumes before use.

`task.jh` uses stable boxed task records, per-CPU queues and an assembly handoff acknowledgement. A task cannot run elsewhere before its outgoing stack pointer is saved. Waiters observe termination after the retired stack and address-space reference are reclaimed. Shared/weak owners protect descriptor and socket lifetimes; locks disable interrupts. New kernel top-level mappings are established before creating user address spaces.

The kernel `std.sys` adapter selects the Jihoo heap and console after ExitBootServices. Its unsupported host-style file and process interfaces return ENOSYS. The kernel and native KEFs use `-mno-red-zone -mgeneral-regs-only`. Task switches preserve x87/SSE state and user FS/GS bases.

`standalone/executable.jh` stages images in a supervisor-only buffer. Normal boots allow KEF and [static Linux ELF](../../docs/linux.md). The shared parser in `elf_header.jh` also runs in the host installer. Each Linux address space uses a separate syscall table. Low fixed-address segments use private copies of page table branches in the reserved 2–8 MiB range. The kernel only relinquishes conventional pages in this range. Firmware mappings stay supervisor-only. The high user region still occupies PML4 slots 128–255.

Separate build modes preserve restricted diagnostics:

```sh
bash tools/build-jihoo-kernel.sh hardware-test
bash tools/build-jihoo-kernel.sh cpu-test
bash tools/build-jihoo-kernel.sh ring3-test
bash tools/build-jihoo-kernel.sh filesystem-test
bash tools/build-jihoo-kernel.sh scheduler-test
bash tools/build-jihoo-kernel.sh shell
bash tools/build-jihoo-kernel.sh hardware-shell
bash tools/build-jihoo-kernel.sh usb-workspace
bash tools/build-jihoo-kernel.sh nvme-shell
```

`hardware-test` stops before device initialization. `hardware-shell` is the polled diskless BSP image with external interrupts, timers, APs, network and storage off. `shell` is a separate diskless timer/scheduler checkpoint. `nvme-shell` supplies the complete normal boot and is selected by `build.sh`. Internal artifacts are under `target/jihoo-kernel/MODE/`; public hardware wrappers copy their EFI to `target/hardware-{test,shell}/esp/EFI/BOOT/BOOTX64.EFI`.

The [USB workspace](../../docs/hardware/usb-workspace.md) is stage 8. It polls a single xHCI controller on the BSP and uses a calibrated timestamp counter for the scheduler clock. The mounted volume is constrained to a validated partition on the boot drive. A failed check selects a temporary RAM volume with embedded programs. Build the full GPT image with `tools/build-usb-workspace.sh` to supply the menu, EFI applications and volume.

See the [migration record](../../docs/jihoo-full-port.md) for earlier checkpoints and the [host tools](../../docs/tools.md) for package selection and KEF layout.

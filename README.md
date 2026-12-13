# kaguyaOS

A hobby x86_64 UEFI operating system written in [Jihoo 2](https://github.com/jihoo-language/jihoo2). The kernel, eight native programs, [disk tool](tools.md), and Jogak driver manager use Jihoo. Assembly handles CPU and syscall boundaries. A [Linux compatibility layer](docs/linux.md) runs selected static x86_64 programs alongside native KEFs. You can edit, compile and run Jihoo programs inside QEMU.

## Build and run

From this checkout, prepare the adjacent compiler once and start QEMU.

```sh
(cd ../jihoo2 && ./dev)
nix develop
./build_insert_run.sh
```

The scripts honor `JIHOO_BIN`, then look for `../jihoo2/out/dev-jihoo`, then `jihoo` on PATH. The tested toolchain is Jihoo 0.6.0 with tinyasm. The Nix shell supplies Clang for assembly, LLVM `ld.lld` for user binaries, Python 3, binutils, QEMU and OVMF. For a manual setup, set `OVMF_BIOS` to the firmware file. `CC` and `JIHOO_LD` select the assembler driver and userspace linker.

Build steps can also be run separately.

```sh
./user/build.sh       # target/jihoo-user/{init,ls,cat,write,rm,ping,wget,edit}.kef
./user/insert.sh      # insert those programs into nvme.img
./build.sh           # target/kaguya/os.efi and esp/EFI/BOOT/BOOTX64.EFI
./run.sh             # rebuild kernel and boot QEMU
```

`KAGUYA_USER_OUTPUT` changes the userspace output directory. `KAGUYA_DISK_IMAGE` changes the image used by insertion and QEMU. `GPU=gop` makes QEMU expose a standard VGA adapter for GOP, and `KAGUYA_CPUS=4` changes the virtual CPU count.

A missing host image is created as a sparse 1 GiB regular file and explicitly initialized by the Jihoo image tool. An existing image must already contain the custom KAGFAT16 layout; an unrecognized image fails without formatting. The kernel also refuses to format unrecognized NVMe volumes during boot. These scripts never install onto physical disks.

The [host tool](tools.md#disk-image-tool) builds with `bash tools/build-kef-tool.sh`. Stop QEMU before updating the image. Run `./build_insert_run.sh` to refresh the programs on an existing image. Subsequent `./run.sh` boots keep the installed programs and files.

The default QEMU machine has two CPUs, virtio-vga, NVMe, an xHCI USB keyboard, and an Intel E1000 NIC with user-mode networking. The boot directory uses a temporary overlay. Use `./run.sh -snapshot` to discard guest changes to the NVMe disk as well. Use `KAGUYA_TRACE=1 ./run.sh` for interrupt and CPU reset logs in `qemu.log`. Serial output defaults to stdio and can be redirected with `KAGUYA_SERIAL=file:serial.log`. Host port forwarding is optional. For UDP on the local machine, set `KAGUYA_HOSTFWD=udp:127.0.0.1:5555-:5555`.

## Work inside kaguyaOS

To install the guest compiler and its library from `../jihoo2`, start with the following command in the development shell. For a separate disk, set `KAGUYA_DISK_IMAGE` to an unused file path.

```sh
KAGUYA_JIHOO=1 ./build_insert_run.sh
```

Optionally add `KAGUYA_BUSYBOX=/path/to/static/busybox` to the same command for additional Linux utilities. Supply an x86_64 static executable. The build never downloads it. Either option works independently.

Try the installed example, then start a small project.

```text
run lib/hello.jh "my OS"
mkdir work
cd work
edit main.jh
```

Type a Jihoo program in the editor.

```jihoo
fn main() {
    println("Built inside kaguyaOS")
}
```

Press **Ctrl-S** to save and **Ctrl-Q** to return. The editor supports ASCII, tabs, LF and CRLF in files up to 16 KiB. Press Ctrl-Q twice to discard changes. The shell's `run` command builds in a fresh temporary directory. Use `jihoo build` to keep an executable.

```text
run main.jh
jihoo build --freestanding main.jh -o hello
./hello > greeting
cat greeting
shutdown
```

Boot the same disk again with `./run.sh` and run `work/hello`. See [Linux programs and guest development](docs/linux.md) for the supported ABI, host file exchange, limitations and tests.

## Jogak

Jogak selects one local package for each driver interface at build time. The kernel owns the interface. Changing an implementation only affects the next normal build and boot. The running system keeps its devices until shutdown.

| Service | Default | Alternative |
|---|---|---|
| `net` | `e1000` for Intel Ethernet | `none` disables NIC probing, DMA and network interrupts |
| `display` | `virtio-gpu` for 2D output with firmware fallback | `gop` uses the UEFI framebuffer only |

```sh
./jogak list
./jogak status
./jogak prefer display gop
./jogak prefer net none
./jogak why display
./jogak independence
./jogak build
```

Run `./build_insert_run.sh` to update the guest programs and boot this profile. In the guest, `jogak status` queries the active devices through [syscall 42](docs/syscall.md#system). For example, if no VirtIO GPU was found, the guest reports `display=gop` even when the host selected `virtio-gpu`. Use `./jogak reset` on the host to restore defaults for the next build.

The local preference file is `target/jogak/profile`. Set `JOGAK_PROFILE` to use a separate file. The normal EFI carries its resolved plan alongside it at `target/kaguya/jogak.profile`. The build accepts one `net=...` and one `display=...` entry from [the catalog](drivers/catalog.jh). Each package supplies a `net_link.jh` or `scanout.jh` module. Unselected package directories stay off the compiler search path. Isolated builds always use `none` and `gop`.

`independence` describes only these two services. The current drivers use Jihoo 2 and firmware. There are no Linux drivers, Wi-Fi packages, live driver changes, or remote repositories in this version.

## Features

- UEFI handoff, GOP output, memory-map validation and runtime shutdown.
- GDT, per-CPU TSS and fault stacks, IDT, ring-3 isolation and [native syscalls](docs/syscall.md) `0..51`.
- ACPI RSDP/XSDT/RSDT/MADT parsing, LAPIC/IOAPIC setup and INIT-SIPI-SIPI AP startup.
- Per-CPU run queues, work stealing, timer preemption, wake IPIs, blocking sleep/wait and safe stack retirement.
- Interrupt-safe locks, shared/weak ownership and generation-based event waits.
- Per-process page tables, NX mappings, frame reclamation and a userspace heap of up to 256 MiB.
- NVMe I/O, KAGFAT16 directories, staged file replacement, descriptor tables and shared file offsets.
- Bounded blocking pipes, inherited standard descriptors and shared-address-space threads.
- xHCI boot-protocol USB keyboard input.
- Software desktop/window rendering, modern PCI virtio-gpu 2D, dirty-region presentation and GOP fallback.
- E1000 IRQ receive, ARP, IPv4, ICMP, UDP sockets, DNS A resolution and client TCP sockets.
- HTTP downloads with streaming, redirects, file output and bounded-pipe backpressure.

The shell supports `help`, `jogak status`, `history`, `status`, `clear`, `shutdown`, `ls`, `mkdir`, `rmdir`, `cd`, `pwd`, `cat`, `write`, `edit`, `rm`, `exec`, `ping`, and `wget`. Use arrows to recall and edit commands, Tab to complete paths and Page Up or Page Down to review output. Quotes and backslashes protect special characters. Pipelines can contain eight programs with `<`, `>` and `>>` redirection.

```text
kaguya> jogak status
net=e1000
display=virtio-gpu
kaguya> write note hello
kaguya> cat note | cat
kaguya> ls > listing
kaguya> exec cat.kef listing
kaguya> ping 10.0.2.2
kaguya> wget http://example.com > page.html
kaguya> shutdown
```

## Verification

Build the standard images, eight programs, verification probe and host tools with Rust commands blocked. The optional `--tests` flag also installs a Linux ABI probe on the test disk, runs the native tests and checks all four Jogak combinations. Use `HOST_CC` to change the host C compiler for those tests.

```sh
bash tools/check-rust-free-build.sh --tests
```

The check uses a test disk in `target/rust-free-check/` and verifies byte-for-byte preservation of an unrecognized image. For a normal boot with a local HTTP fixture, select the default drivers and use a disposable QEMU snapshot.

```sh
python3 tools/gpu-smoke.py --disk-image target/rust-free-check/nvme.img --jogak --editor --linux --abi --network --cpus 4 --require-smp --shutdown
python3 tools/gpu-smoke.py --disk-image target/rust-free-check/nvme.img --jogak --backend gop --shutdown
```

The second boot exercises GOP fallback on a machine without a VirtIO GPU. Smoke tests save screenshots and serial logs under `--output PATH` (default `/tmp/kaguya-gpu-smoke`). Guest writes are discarded.

For focused checks run `bash tools/test-jogak.sh` or any `bash tools/test-jihoo-*.sh` script by its individual name. The Jihoo tests cover allocation, page tables, PCI, file data, FAT metadata, RAM disk bounds, runtime behavior and concurrent pipes. The [migration record](docs/jihoo-full-port.md) explains the older comparison harnesses.

## Physical hardware milestones

Use the isolated diagnostic image for a first hardware boot:

```sh
./tools/build-hardware-test.sh
python3 tools/gpu-smoke.py --hardware-test
```

Its artifact is `target/hardware-test/esp/EFI/BOOT/BOOTX64.EFI`. It validates GOP, UEFI ExitBootServices, the memory map and kernel collection/heap cleanup, then halts at `HARDWARE TEST READY`. It does not start PCI devices, replacement page tables, timers, APs or userspace.

After that diagnostic succeeds, build the separate diskless shell:

```sh
./tools/build-hardware-shell.sh
python3 tools/gpu-smoke.py --hardware-shell --shell-io --shutdown
python3 tools/gpu-smoke.py --hardware-shell --resolution 2560x1440
python3 tools/gpu-smoke.py --hardware-shell --usb-mouse --keyboard-stress
python3 tools/gpu-smoke.py --hardware-shell --no-keyboard
```

Its artifact is `target/hardware-shell/esp/EFI/BOOT/BOOTX64.EFI`. Copy the selected artifact to `EFI/BOOT/BOOTX64.EFI` on a prepared FAT32 UEFI boot USB, using firmware settings that permit an unsigned image. The build scripts do not write the USB.

The diskless shell installs GDT/IDT, page tables and a cooperative BSP scheduler. It embeds `init`, `ls`, `cat`, `write`, and `rm` in a fresh temporary 8 MiB RAM filesystem. External interrupts remain disabled in kernel and userspace: USB is polled, and storage, network, timers and APs remain off. Polling can keep one CPU busy. Changes disappear on shutdown or reboot.

Connect a boot-protocol wired USB keyboard directly before boot. Only the selected xHCI controller is enabled; enumeration stops after the first usable keyboard. Select another controller with `KAGUYA_XHCI_INDEX=1 ./tools/build-hardware-shell.sh`. Hubs, hotplug, NKRO-only keyboards and endpoint recovery are unsupported. xHCI supports firmware ownership handoff, 32/64-byte contexts, scratchpad pages and bounded port reset waits; real controllers may need additional quirks.

The former Rust diskless shell was physically tested at 2560×1440 in September 2026, including USB input, file utilities and shutdown. The replacement Jihoo images have been tested in QEMU; they still need physical-hardware validation. Normal NVMe/network/SMP builds are separate from these restricted hardware milestones.

## Source map

| Area | Jihoo implementation |
|---|---|
| UEFI boot and architecture glue | `src/jihoo/standalone/` |
| Scheduler and ownership | `task.jh`, `shared.jh`, `kernel_sync.jh` |
| Memory and executable loading | `heap.jh`, `frame.jh`, `paging.jh`, `space.jh`, `kef.jh`, `elf.jh`, `elf_header.jh` |
| Linux compatibility | `standalone/executable.jh`, `standalone/linux*.jh`, `linux_vm.jh`, `user_layout.jh` |
| Files, descriptors and pipes | `filesystem.jh`, `fat.jh`, `file_table.jh`, `pipe_owner.jh` |
| Hardware | `pci.jh`, `nvme.jh`, `xhci.jh`, `acpi.jh` |
| Jogak and driver packages | `tools/jogak/main.jh`, `drivers/catalog.jh`, `drivers/display/`, `drivers/net/` |
| Graphics and console | `display.jh`, `console.jh`, `font/basic.jh` |
| Network protocols | `net_base.jh`, `net_wire.jh`, `net_udp.jh`, `net_dns.jh`, `net_tcp.jh` |
| Kernel standard-library adapter | `src/jihoo/runtime/std/sys.jh` |
| Userspace | `user/jihoo/` |
| Host image tool | `tools/kef-tool/main.jh` |

Paths without a directory prefix in the table are under `src/jihoo/`. See [docs/syscall.md](docs/syscall.md) for the userspace ABI.

## Limitations

This is an experimental OS. Keep backups and use trusted programs. [KAGFAT16](tools.md#disk-image-tool) has 256 entries across all directories and no journal. The Linux layer supports selected static binaries with one thread, x87 and SSE. Programs requiring a dynamic linker, fork, AVX or a graphical environment are unsupported.

Networking uses a static QEMU IPv4 configuration. DNS has one outstanding fixed-ID query. TCP is client-only, without listening sockets, out-of-order reassembly, congestion control or TIME_WAIT. The HTTP client lacks TLS. Virtio desktop output is bounded to 1920×1080, while the direct GOP diagnostic and diskless console follow the firmware resolution. ACPI SMP supports up to 64 enabled xAPIC CPUs through the first IOAPIC. Physical NIC, NVMe, GPU and multiprocessor hardware remain unverified.
